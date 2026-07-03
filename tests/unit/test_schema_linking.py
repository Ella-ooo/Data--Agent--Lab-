from pathlib import Path

from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.catalog.profiler import profile
from data_agent_lab.validation.schema_linking import build_schema_linking_diagnostics


ROOT = Path(__file__).resolve().parents[2]
MULTI_TABLE_DATA = ROOT / "examples/multi_table"


def test_schema_linking_ranks_shared_join_key():
    conn, catalog = ingest(MULTI_TABLE_DATA)
    prof = profile(conn, catalog)
    diagnostics = build_schema_linking_diagnostics(prof)
    conn.close()

    assert diagnostics["candidate_count"] > 0
    top = diagnostics["top_candidates"][0]
    assert top["left_column"] == "customer_id"
    assert top["right_column"] == "customer_id"
    assert top["score"] >= 0.8
