from data_agent_lab.agents.plan_dag import attach_plan_dag
from data_agent_lab.validation.plan_semantics import verify_plan_semantics


def test_attach_plan_dag_adds_tool_policy():
    plan = {
        "task_type": "descriptive",
        "aggregation_grain": "group",
        "required_operations": ["aggregate", "rank"],
        "steps": [
            {"op": "aggregate", "metric": "revenue", "agg": "sum"},
            {"op": "rank", "by": "total_revenue", "order": "desc"},
        ],
        "expected_result_columns": ["segment", "total_revenue"],
        "uses_limit": False,
    }

    enriched = attach_plan_dag(plan)
    checks = verify_plan_semantics(enriched)

    assert enriched["dag"]["edges"] == [{"from": "n1_aggregate", "to": "n2_rank"}]
    assert enriched["tool_policy"]["n1_aggregate"]["tool"] == "duckdb_sql"
    assert all(check.passed for check in checks if check.name == "plan_dag_tool_policy")
