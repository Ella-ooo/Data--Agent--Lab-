import json

from data_agent_lab.agents.llm_planner import plan_analysis
from data_agent_lab.agents.pipeline import analyze
from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.catalog.profiler import profile

from tests.unit.test_pipeline import REVENUE_DATA


class FakeLLMClient:
    def __init__(self, response: dict | str) -> None:
        self.response = response

    def complete(self, prompt: str, *, system: str = "", temperature: float = 0.0) -> str:
        if isinstance(self.response, str):
            return self.response
        return json.dumps(self.response)


def _profile_revenue():
    conn, catalog = ingest(REVENUE_DATA)
    prof = profile(conn, catalog)
    conn.close()
    return prof


def test_llm_planner_accepts_grounded_plan():
    prof = _profile_revenue()
    plan = {
        "version": 1,
        "task_type": "descriptive",
        "tables": ["revenue"],
        "columns": ["revenue", "category", "month"],
        "aggregation_grain": "global",
        "required_operations": ["filter", "aggregate"],
        "steps": [
            {"op": "filter", "filters": [{"column": "category", "op": "=", "value": "Electronics"}]},
            {"op": "aggregate", "metric": "revenue", "agg": "sum"},
        ],
        "expected_result_columns": ["total_revenue"],
        "expect_nonempty": True,
        "uses_limit": False,
        "filters": [
            {"column": "category", "op": "=", "value": "Electronics"},
            {"column": "month", "op": "=", "value": "2024-02"},
        ],
    }

    result = plan_analysis(
        "What was Electronics revenue in 2024-02?",
        prof,
        mode="llm",
        llm_client=FakeLLMClient(plan),
    )

    assert result.source == "llm"
    assert all(check.passed for check in result.checks)


def test_auto_planner_falls_back_on_ungrounded_llm_plan():
    prof = _profile_revenue()
    bad_plan = {
        "version": 1,
        "task_type": "descriptive",
        "tables": ["made_up_table"],
        "columns": ["made_up_column"],
        "aggregation_grain": "global",
        "required_operations": ["aggregate"],
        "steps": [{"op": "aggregate", "metric": "made_up_column", "agg": "sum"}],
        "expected_result_columns": ["total_made_up_column"],
        "expect_nonempty": True,
        "uses_limit": False,
    }

    result = plan_analysis(
        "What was Electronics revenue in 2024-02?",
        prof,
        mode="auto",
        llm_client=FakeLLMClient(bad_plan),
    )

    assert result.source == "heuristic"
    assert result.plan["tables"] == ["revenue"]
    assert result.checks[0].details["fallback_reason"].startswith("invalid_llm_plan")


def test_auto_planner_falls_back_on_blocked_tool_policy():
    prof = _profile_revenue()
    bad_plan = {
        "version": 1,
        "task_type": "descriptive",
        "tables": ["revenue"],
        "columns": ["revenue"],
        "aggregation_grain": "global",
        "required_operations": ["shell_exec"],
        "steps": [{"op": "shell_exec", "cmd": "rm -rf /"}],
        "expected_result_columns": ["total_revenue"],
        "expect_nonempty": True,
        "uses_limit": False,
    }

    result = plan_analysis(
        "What was Electronics revenue in 2024-02?",
        prof,
        mode="auto",
        llm_client=FakeLLMClient(bad_plan),
    )

    assert result.source == "heuristic"
    assert "invalid_llm_plan" in result.checks[0].details["fallback_reason"]


def test_pipeline_can_run_with_fake_llm_planner():
    plan = {
        "version": 1,
        "task_type": "descriptive",
        "tables": ["revenue"],
        "columns": ["revenue", "category", "month"],
        "aggregation_grain": "global",
        "required_operations": ["filter", "aggregate"],
        "steps": [
            {"op": "filter", "filters": [
                {"column": "category", "op": "=", "value": "Electronics"},
                {"column": "month", "op": "=", "value": "2024-02"},
            ]},
            {"op": "aggregate", "metric": "revenue", "agg": "sum"},
        ],
        "expected_result_columns": ["total_revenue"],
        "expect_nonempty": True,
        "uses_limit": False,
        "filters": [
            {"column": "category", "op": "=", "value": "Electronics"},
            {"column": "month", "op": "=", "value": "2024-02"},
        ],
    }

    result = analyze(
        "What was Electronics revenue in 2024-02?",
        REVENUE_DATA,
        planner_mode="llm",
        llm_client=FakeLLMClient(plan),
    )

    assert result.status == "completed"
    assert result.plan["planner_source"] == "llm"
    assert "1500" in result.answer
