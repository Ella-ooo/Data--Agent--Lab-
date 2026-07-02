import importlib.util
import json

import pytest

from data_agent_lab.agents.pipeline import analyze

from tests.unit.test_pipeline import BROKEN_JOIN_DATA, REVENUE_DATA


def test_auto_orchestrator_falls_back_without_graph_extra(tmp_path):
    result = analyze(
        "What was Electronics revenue in 2024-02?",
        REVENUE_DATA,
        runs_dir=tmp_path,
        orchestrator="auto",
    )

    assert result.status == "completed"
    assert "1500" in result.answer
    meta = json.loads((result.run_root / "meta.json").read_text(encoding="utf-8"))
    if importlib.util.find_spec("langgraph") is None:
        assert meta["orchestrator"] == "sync"


@pytest.mark.skipif(importlib.util.find_spec("langgraph") is None, reason="LangGraph extra not installed")
def test_graph_orchestrator_writes_trace(tmp_path):
    result = analyze(
        "What was Electronics revenue in 2024-02?",
        REVENUE_DATA,
        runs_dir=tmp_path,
        orchestrator="graph",
    )

    assert result.status == "completed"
    assert "1500" in result.answer
    trace = json.loads((result.run_root / "orchestration/trace.json").read_text(encoding="utf-8"))
    assert trace["orchestrator"] == "graph"
    assert [node["node"] for node in trace["nodes"]] == [
        "initialize",
        "profile",
        "plan_execute",
        "inspect_claim",
        "validation_gate",
        "finalize_report",
    ]
    gate = [node for node in trace["nodes"] if node["node"] == "validation_gate"][0]
    assert gate["details"]["decision"] == "report"


@pytest.mark.skipif(importlib.util.find_spec("langgraph") is None, reason="LangGraph extra not installed")
def test_graph_orchestrator_routes_blocked_validation(tmp_path):
    result = analyze(
        "What is total order amount by customer name?",
        BROKEN_JOIN_DATA,
        runs_dir=tmp_path,
        orchestrator="graph",
    )

    assert result.status == "failed"
    assert result.answer.startswith("[BLOCKED: critical validation failure]")
    trace = json.loads((result.run_root / "orchestration/trace.json").read_text(encoding="utf-8"))
    node_names = [node["node"] for node in trace["nodes"]]
    assert node_names.index("inspect_claim") < node_names.index("validation_gate")
    gate = [node for node in trace["nodes"] if node["node"] == "validation_gate"][0]
    assert gate["details"]["decision"] == "blocked"
    assert gate["details"]["worst_severity"] == "critical"
