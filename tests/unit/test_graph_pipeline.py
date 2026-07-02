import importlib.util
import json

import pytest

from data_agent_lab.agents.pipeline import analyze

from tests.unit.test_pipeline import REVENUE_DATA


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
        "finalize_report",
    ]
