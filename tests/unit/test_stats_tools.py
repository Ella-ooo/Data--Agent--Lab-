from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.tools.stats import run_linear_regression

from tests.unit.test_pipeline import REGRESSION_DATA


def test_linear_regression_returns_diagnostics(tmp_path):
    conn, _ = ingest(REGRESSION_DATA)
    result = run_linear_regression(
        conn,
        table="drivers",
        target="sales",
        features=["ad_spend", "discount"],
        output_csv=tmp_path / "result.csv",
    )
    conn.close()

    assert result.error is None
    assert result.output_csv.exists()
    assert result.diagnostics["n_raw"] == 6
    assert result.diagnostics["n_used"] == 6
    assert result.diagnostics["r_squared"] is not None
    assert "ad_spend" in result.diagnostics["vif_by_feature"]
    assert "vif" in result.preview[0]
