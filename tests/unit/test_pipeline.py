"""End-to-end pipeline tests."""

from pathlib import Path
import json

from data_agent_lab.agents.pipeline import analyze
from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.catalog.profiler import profile
from data_agent_lab.validation.data_checks import validate_join_loss

ROOT = Path(__file__).resolve().parents[2]
REVENUE_DATA = ROOT / "tests/golden/csv_revenue_agg/data"
QUALITY_DATA = ROOT / "tests/golden/csv_quality_profile/data"
AVG_TRAP_DATA = ROOT / "tests/golden/avg_of_avgs_trap/data"
JOIN_LOSS_DATA = ROOT / "tests/golden/join_loss_orphans/data"
BROKEN_JOIN_DATA = ROOT / "tests/golden/broken_join_block/data"
TEXT_YEAR_DATA = ROOT / "tests/golden/text_year_extraction/data"
ANOMALY_DATA = ROOT / "tests/golden/monthly_anomaly/data"
GROUPED_ANOMALY_DATA = ROOT / "tests/golden/grouped_anomaly/data"
REGRESSION_DATA = ROOT / "tests/golden/linear_regression_drivers/data"
DIRTY_JOIN_DATA = ROOT / "tests/golden/dirty_join_normalized/data"
KAGGLE_CHURN_DATA = ROOT / "examples/kaggle/customer-churn-risk/data"
KAGGLE_CLASSIFICATION_DATA = ROOT / "examples/kaggle/churn-classification/data"


def test_profile_csv_folder():
    conn, catalog = ingest(REVENUE_DATA)
    prof = profile(conn, catalog)
    assert prof.tables[0].row_count == 6
    conn.close()


def test_analyze_revenue_question():
    result = analyze("What was Electronics revenue in 2024-02?", REVENUE_DATA)
    assert result.status == "completed"
    assert "1500" in result.answer


def test_analyze_null_rate_question():
    result = analyze("Which column has the highest null rate?", QUALITY_DATA)
    assert result.status == "completed"
    assert result.answer.lower() == "notes"


def test_analyze_overall_average_uses_global_grain():
    result = analyze("What is the overall average rating?", AVG_TRAP_DATA)
    assert result.status == "completed"
    assert result.plan["aggregation_grain"] == "global"
    assert result.plan["steps"][-1]["agg"] == "avg"
    assert "AVG" in result.sql
    assert float(result.answer) == 9.0


def test_join_loss_validator_reports_unmatched_right_rows():
    conn, catalog = ingest(JOIN_LOSS_DATA)
    prof = profile(conn, catalog)
    plan = {
        "join": {"left": prof.tables[0].name, "right": prof.tables[1].name, "on": "customer_id"},
    }

    checks = validate_join_loss(conn, plan)
    conn.close()

    assert {c.name for c in checks} == {"join_loss", "broken_join"}
    check = [c for c in checks if c.name == "join_loss"][0]
    assert check.name == "join_loss"
    assert check.passed is False
    assert check.severity.value == "warning"
    assert check.details["left_unmatched"] == 0
    assert check.details["right_unmatched"] == 1
    assert check.details["right_loss_ratio"] == 0.2
    broken = [c for c in checks if c.name == "broken_join"][0]
    assert broken.passed is True
    assert broken.severity.value == "info"


def test_analyze_join_loss_records_validation_warning():
    result = analyze("What is total order amount by customer name?", JOIN_LOSS_DATA)
    assert result.status == "completed"
    assert "125" in result.answer

    validation = json.loads((result.run_root / "validation/validation_log.json").read_text(encoding="utf-8"))
    join_checks = [c for c in validation["checks"] if c["name"] == "join_loss"]
    assert join_checks
    assert join_checks[0]["severity"] == "warning"
    assert join_checks[0]["details"]["right_unmatched"] == 1


def test_broken_join_validator_reports_critical_failure():
    conn, catalog = ingest(BROKEN_JOIN_DATA)
    prof = profile(conn, catalog)
    plan = {
        "join": {"left": prof.tables[0].name, "right": prof.tables[1].name, "on": "customer_id"},
    }

    checks = validate_join_loss(conn, plan)
    conn.close()

    broken = [c for c in checks if c.name == "broken_join"][0]
    assert broken.passed is False
    assert broken.severity.value == "critical"
    assert broken.details["joined_rows"] == 0
    assert broken.details["left_loss_ratio"] == 1.0
    assert broken.details["right_loss_ratio"] == 1.0


def test_analyze_broken_join_blocks_answer():
    result = analyze("What is total order amount by customer name?", BROKEN_JOIN_DATA)
    assert result.status == "failed"
    assert result.answer.startswith("[BLOCKED: critical validation failure]")

    validation = json.loads((result.run_root / "validation/validation_log.json").read_text(encoding="utf-8"))
    broken_checks = [c for c in validation["checks"] if c["name"] == "broken_join"]
    assert broken_checks
    assert broken_checks[0]["severity"] == "critical"


def test_analyze_text_field_year_extraction():
    result = analyze("What was total revenue for contracts signed in 2020?", TEXT_YEAR_DATA)
    assert result.status == "completed"
    assert result.plan["required_operations"] == ["extract_field", "filter", "aggregate"]
    assert result.plan["extraction_steps"]
    assert "regexp_extract" in result.sql
    assert "2020" in result.sql
    assert "1800" in result.answer


def test_analyze_monthly_anomaly_detection():
    result = analyze("Find abnormal revenue changes by month.", ANOMALY_DATA)
    assert result.status == "completed"
    assert result.plan["task_type"] == "anomaly_detection"
    assert result.plan["anomaly"]["methods"] == ["rolling_baseline", "z_score", "percent_change", "lag_change"]
    assert "2024-04" in result.answer
    assert "abs_change" in result.answer
    assert "rolling_mean" in result.sql
    assert "percent_change" in result.sql
    assert "z_score" in result.sql

    diagnostics = json.loads((result.run_root / "outputs/anomaly_diagnostics.json").read_text(encoding="utf-8"))
    assert diagnostics["top_anomaly"]["month"] == "2024-04"
    assert diagnostics["top_anomaly_metrics"]["triggered_methods"] == ["z_score", "percent_change", "lag_change"]
    validation = json.loads((result.run_root / "validation/validation_log.json").read_text(encoding="utf-8"))
    check_names = {check["name"] for check in validation["checks"]}
    assert "anomaly_methods_declared" in check_names
    assert "anomaly_top_score" in check_names
    assert (result.run_root / "outputs/figure_manifest.json").exists()
    assert (result.run_root / "outputs/figures/anomaly_scores.png").exists()
    assert (result.run_root / "outputs/figures/figure_claim_consistency.json").exists()


def test_analyze_grouped_monthly_anomaly_detection():
    result = analyze("Find abnormal revenue changes by month by segment.", GROUPED_ANOMALY_DATA)
    assert result.status == "completed"
    assert result.plan["task_type"] == "anomaly_detection"
    assert result.plan["anomaly"]["group_by"] == ["segment"]
    assert 'PARTITION BY "segment"' in result.sql
    assert "Enterprise" in result.answer
    assert "2024-04" in result.answer

    diagnostics = json.loads((result.run_root / "outputs/anomaly_diagnostics.json").read_text(encoding="utf-8"))
    assert diagnostics["grouped"] is True
    assert diagnostics["group_by"] == ["segment"]
    assert diagnostics["top_anomaly"]["segment"] == "Enterprise"
    assert "Enterprise" in diagnostics["group_values_in_preview"]["segment"]


def test_analyze_linear_regression_key_driver():
    result = analyze("Run regression and explain key drivers of sales.", REGRESSION_DATA)
    assert result.status == "completed"
    assert result.plan["task_type"] == "regression"
    assert "ad_spend" in result.answer
    assert (result.run_root / "outputs/result.csv").exists()
    diagnostics = json.loads((result.run_root / "outputs/regression_diagnostics.json").read_text(encoding="utf-8"))
    assert diagnostics["n_used"] == 6
    assert diagnostics["r_squared"] is not None
    assert diagnostics["max_vif"] == "inf"
    validation = json.loads((result.run_root / "validation/validation_log.json").read_text(encoding="utf-8"))
    check_names = {check["name"] for check in validation["checks"]}
    assert "regression_sample_size" in check_names
    assert "regression_multicollinearity" in check_names
    assert validation["worst_severity"] == "warning"
    assert (result.run_root / "outputs/figures/regression_coefficients.png").exists()


def test_analyze_kaggle_churn_highest_risk_segment():
    result = analyze("Which customer segment has the highest average churn risk?", KAGGLE_CHURN_DATA)
    assert result.status == "completed"
    assert result.plan["aggregation_grain"] == "group"
    assert result.plan["steps"][-1]["op"] == "rank"
    assert "AVG" in result.sql
    assert 'ORDER BY "avg_churn_risk" DESC' in result.sql
    assert "SMB" in result.answer


def test_analyze_kaggle_churn_baseline_submission():
    result = analyze("Train a baseline model to predict churn risk and create a submission file.", KAGGLE_CHURN_DATA)
    assert result.status == "completed"
    assert result.plan["task_type"] == "ml_baseline"
    assert "submission" in result.answer.lower()
    assert (result.run_root / "outputs/submission.csv").exists()
    assert (result.run_root / "outputs/ml_metrics.json").exists()
    assert (result.run_root / "outputs/feature_importance.csv").exists()

    metrics = json.loads((result.run_root / "outputs/ml_metrics.json").read_text(encoding="utf-8"))
    assert metrics["target"] == "churn_risk"
    assert metrics["submission_rows"] == 10
    assert metrics["validation_rows"] == 3
    assert metrics["mae"] is not None
    validation = json.loads((result.run_root / "validation/validation_log.json").read_text(encoding="utf-8"))
    check_names = {check["name"] for check in validation["checks"]}
    assert "ml_submission_artifact" in check_names
    assert "ml_validation_metric" in check_names
    manifest = json.loads((result.run_root / "artifact_manifest.json").read_text(encoding="utf-8"))
    artifacts = {item["name"]: item for item in manifest["artifacts"]}
    assert artifacts["submission_csv"]["exists"] is True
    assert artifacts["ml_metrics"]["exists"] is True
    assert artifacts["python_sandbox_log"]["exists"] is True
    assert artifacts["figure_manifest"]["exists"] is True
    assert artifacts["figure_claim_consistency"]["exists"] is True
    assert artifacts["blind_inspector"]["exists"] is True
    assert artifacts["clarification"]["exists"] is True
    assert artifacts["dependency_lock"]["exists"] is True
    assert artifacts["docker_metadata"]["exists"] is True
    assert artifacts["repro_notebook"]["exists"] is True
    assert (result.run_root / "outputs/figures/ml_predictions.png").exists()


def test_analyze_kaggle_binary_classification_submission():
    result = analyze(
        "Train a classification model to predict churned customers and create a submission file.",
        KAGGLE_CLASSIFICATION_DATA,
    )
    assert result.status == "completed"
    assert result.plan["task_type"] == "ml_baseline"
    assert result.plan["ml"]["target"] == "churned"
    assert result.plan["ml"]["problem_type"] == "binary_classification"
    assert "submission" in result.answer.lower()

    metrics = json.loads((result.run_root / "outputs/ml_metrics.json").read_text(encoding="utf-8"))
    assert metrics["engine"] == "sklearn_pipeline"
    assert metrics["problem_type"] == "binary_classification"
    assert metrics["submission_rows"] == 12
    assert metrics["accuracy"] is not None
    assert metrics["selected_model"] in {"LogisticRegression", "RandomForestClassifier"}
    assert metrics["candidate_models"]
    assert "plan" in metrics["categorical_features"]
    assert "region" in metrics["categorical_features"]

    submission = (result.run_root / "outputs/submission.csv").read_text(encoding="utf-8")
    assert "customer_id,predicted_churned" in submission
    validation = json.loads((result.run_root / "validation/validation_log.json").read_text(encoding="utf-8"))
    range_checks = [check for check in validation["checks"] if check["name"] == "ml_prediction_range"]
    assert range_checks
    assert range_checks[-1]["passed"] is True


def test_analyze_dirty_join_uses_normalized_key():
    result = analyze("What is total order amount by customer name?", DIRTY_JOIN_DATA)
    assert result.status == "completed"
    assert result.plan["join"]["normalization"] == "deterministic_text"
    assert "regexp_replace" in result.sql
    assert "125" in result.answer


def test_run_artifacts_created():
    result = analyze("What was Electronics revenue in 2024-02?", REVENUE_DATA)
    root = result.run_root
    assert (root / "catalog/profile.json").exists()
    assert (root / "plan/plan_semantics.json").exists()
    assert (root / "code/queries.sql").exists()
    assert (root / "report/report.md").exists()
    assert (root / "evaluator/test_task.py").exists()
    manifest = json.loads((root / "artifact_manifest.json").read_text(encoding="utf-8"))
    artifacts = {item["name"]: item for item in manifest["artifacts"]}
    assert artifacts["report_md"]["exists"] is True
    assert artifacts["validation_log"]["exists"] is True
    assert artifacts["result_csv"]["exists"] is True
    assert artifacts["checkpoint_index"]["exists"] is True
    assert artifacts["schema_linking"]["exists"] is True
    assert artifacts["blind_inspector"]["exists"] is True
    assert artifacts["clarification"]["exists"] is True
    assert artifacts["dependency_lock"]["exists"] is True
    assert artifacts["docker_metadata"]["exists"] is True
    assert artifacts["repro_notebook"]["exists"] is True
    inspection = json.loads((root / "validation/blind_inspector.json").read_text(encoding="utf-8"))
    assert inspection["read_only_sql"] is True
    clarification = json.loads((root / "validation/clarification.json").read_text(encoding="utf-8"))
    assert "needs_clarification" in clarification
    checkpoint_index = json.loads((root / "checkpoints/index.json").read_text(encoding="utf-8"))
    assert [item["node"] for item in checkpoint_index["checkpoints"]] == [
        "initialize",
        "profile",
        "plan_execute",
        "inspect_claim",
        "validation_gate",
        "finalize_report",
    ]
