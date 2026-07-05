"""Plan DAG and tool-policy helpers."""

from __future__ import annotations

from typing import Any


TOOL_POLICY = {
    "profile_nulls": {"tool": "profiler", "mode": "read_only"},
    "filter": {"tool": "duckdb_sql", "mode": "read_only"},
    "aggregate": {"tool": "duckdb_sql", "mode": "read_only"},
    "rank": {"tool": "duckdb_sql", "mode": "read_only"},
    "join": {"tool": "duckdb_sql", "mode": "read_only"},
    "window": {"tool": "duckdb_sql", "mode": "read_only"},
    "extract_field": {"tool": "duckdb_sql", "mode": "read_only"},
    "fit_regression": {"tool": "statsmodels", "mode": "read_only"},
    "fit_baseline_model": {"tool": "python_pandas_sandbox", "mode": "restricted"},
    "predict": {"tool": "python_pandas_sandbox", "mode": "restricted"},
    "write_submission": {"tool": "artifact_writer", "mode": "write_outputs_only"},
}


def attach_plan_dag(plan: dict[str, Any]) -> dict[str, Any]:
    if plan.get("dag") and plan.get("tool_policy"):
        return plan
    nodes = []
    edges = []
    policy: dict[str, dict[str, str]] = {}
    previous_id = None
    for idx, step in enumerate(plan.get("steps", []), start=1):
        op = step.get("op", "unknown")
        node_id = f"n{idx}_{op}"
        nodes.append({"id": node_id, "op": op, "config": step})
        if previous_id:
            edges.append({"from": previous_id, "to": node_id})
        previous_id = node_id
        policy[node_id] = TOOL_POLICY.get(op, {"tool": "unknown", "mode": "blocked"})
    return {
        **plan,
        "dag": {"nodes": nodes, "edges": edges},
        "tool_policy": policy,
    }


def enforce_tool_policy(plan: dict[str, Any]) -> list[dict[str, str]]:
    """Return blocked DAG nodes that cannot be executed under the local policy."""
    blocked: list[dict[str, str]] = []
    nodes = (plan.get("dag") or {}).get("nodes") or []
    policy = plan.get("tool_policy") or {}
    for node in nodes:
        node_id = node.get("id")
        item = policy.get(node_id, {})
        if item.get("tool") in {None, "unknown"} or item.get("mode") == "blocked":
            blocked.append(
                {
                    "node_id": str(node_id),
                    "op": str(node.get("op")),
                    "tool": str(item.get("tool", "unknown")),
                    "mode": str(item.get("mode", "blocked")),
                }
            )
    return blocked
