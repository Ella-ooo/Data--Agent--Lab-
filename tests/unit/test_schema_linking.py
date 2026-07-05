from pathlib import Path

from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.catalog.profiler import profile
from data_agent_lab.validation.schema_linking import build_schema_linking_diagnostics


ROOT = Path(__file__).resolve().parents[2]
MULTI_TABLE_DATA = ROOT / "examples/multi_table"
DIRTY_JOIN_DATA = ROOT / "tests/golden/dirty_join_normalized/data"


def test_schema_linking_ranks_shared_join_key():
    conn, catalog = ingest(MULTI_TABLE_DATA)
    prof = profile(conn, catalog)
    diagnostics = build_schema_linking_diagnostics(prof, conn)
    conn.close()

    assert diagnostics["candidate_count"] > 0
    assert diagnostics["sampled"] is True
    top = diagnostics["top_candidates"][0]
    assert top["left_column"] == "customer_id"
    assert top["right_column"] == "customer_id"
    assert top["exact_overlap"] == 1.0
    assert top["score"] >= 0.8


def test_schema_linking_scores_normalized_dirty_join_key():
    conn, catalog = ingest(DIRTY_JOIN_DATA)
    prof = profile(conn, catalog)
    diagnostics = build_schema_linking_diagnostics(prof, conn)
    conn.close()

    top = diagnostics["top_candidates"][0]
    assert top["left_column"] == "customer_key"
    assert top["right_column"] == "customer_key"
    assert top["exact_overlap"] == 0.0
    assert top["normalized_overlap"] == 1.0
    assert "normalized_value_overlap" in top["reasons"]
    assert top["score"] >= 0.9
