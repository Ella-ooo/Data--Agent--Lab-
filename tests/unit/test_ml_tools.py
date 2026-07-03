from pathlib import Path

from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.tools.ml import run_tabular_baseline


ROOT = Path(__file__).resolve().parents[2]
KAGGLE_CHURN_DATA = ROOT / "examples/kaggle/customer-churn-risk/data"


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
    assert result.metrics["validation_strategy"] == "last_30_percent_holdout"
    assert result.metrics["mae"] is not None
    assert (tmp_path / "submission.csv").exists()
    assert (tmp_path / "ml_metrics.json").exists()
    assert (tmp_path / "feature_importance.csv").exists()
    assert "predicted_churn_risk" in result.preview[0]
