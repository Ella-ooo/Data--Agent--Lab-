from pathlib import Path

from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.tools.ml import run_tabular_baseline


ROOT = Path(__file__).resolve().parents[2]
KAGGLE_CHURN_DATA = ROOT / "examples/kaggle/customer-churn-risk/data"
KAGGLE_CLASSIFICATION_DATA = ROOT / "examples/kaggle/churn-classification/data"


def test_run_tabular_baseline_writes_submission_artifacts(tmp_path):
    conn, catalog = ingest(KAGGLE_CHURN_DATA)
    table = catalog.tables[0].name

    result = run_tabular_baseline(
        conn,
        table=table,
        target="churn_risk",
        id_col="customer_id",
        output_csv=tmp_path / "submission.csv",
        metrics_json=tmp_path / "ml_metrics.json",
        feature_importance_csv=tmp_path / "feature_importance.csv",
    )
    conn.close()

    assert result.error is None
    assert result.metrics["target"] == "churn_risk"
    assert result.metrics["submission_rows"] == 10
    assert result.metrics["feature_count"] >= 1
    assert result.metrics["validation_strategy"] in {"holdout_30_percent_random", "last_30_percent_holdout"}
    assert result.metrics["mae"] is not None
    assert result.metrics["problem_type"] == "regression"
    assert result.metrics["engine"] == "sklearn_pipeline"
    assert result.metrics["selected_model"] in {"Ridge", "RandomForestRegressor"}
    assert len(result.metrics["candidate_models"]) >= 2
    assert (tmp_path / "submission.csv").exists()
    assert (tmp_path / "ml_metrics.json").exists()
    assert (tmp_path / "feature_importance.csv").exists()
    assert "predicted_churn_risk" in result.preview[0]


def test_run_tabular_baseline_binary_classification_metrics(tmp_path):
    conn, catalog = ingest(KAGGLE_CLASSIFICATION_DATA)
    table = catalog.tables[0].name

    result = run_tabular_baseline(
        conn,
        table=table,
        target="churned",
        id_col="customer_id",
        output_csv=tmp_path / "submission.csv",
        metrics_json=tmp_path / "ml_metrics.json",
        feature_importance_csv=tmp_path / "feature_importance.csv",
    )
    conn.close()

    assert result.error is None
    assert result.metrics["target"] == "churned"
    assert result.metrics["problem_type"] == "binary_classification"
    assert result.metrics["engine"] == "sklearn_pipeline"
    assert result.metrics["selected_model"] in {"LogisticRegression", "RandomForestClassifier"}
    assert len(result.metrics["candidate_models"]) >= 2
    assert result.metrics["submission_rows"] == 12
    assert result.metrics["accuracy"] is not None
    assert result.metrics["feature_count"] >= 4
    assert "plan" in result.metrics["categorical_features"]
    assert "region" in result.metrics["categorical_features"]
    assert 0 <= result.metrics["prediction_min"] <= result.metrics["prediction_max"] <= 1
    assert "predicted_churned" in result.preview[0]
