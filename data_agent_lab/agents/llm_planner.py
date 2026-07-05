"""Optional LLM-backed planner with deterministic fallback."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from data_agent_lab.agents.llm_client import LLMClient
from data_agent_lab.agents.plan_dag import attach_plan_dag, enforce_tool_policy
from data_agent_lab.agents.planner import classify_and_plan, enrich_plan_with_extractions
from data_agent_lab.catalog.schema import DataProfile
from data_agent_lab.validation.types import Severity, ValidationCheck

PlannerMode = Literal["heuristic", "auto", "llm"]


SYSTEM_PROMPT = """You are the planner for Data-Agent-Lab.
Return one JSON object only. Do not include markdown or prose.
The plan must use only tables and columns from the provided profile.
Prefer simple, verifiable plans with explicit required_operations, steps,
expected_result_columns, aggregation_grain, expect_nonempty, and uses_limit.
Do not write SQL. Do not invent columns, tools, or datasets."""


@dataclass
class PlanningResult:
    plan: dict[str, Any]
    source: str
    checks: list[ValidationCheck]


def plan_analysis(
    question: str,
    profile: DataProfile,
    *,
    mode: PlannerMode = "heuristic",
    llm_client: LLMClient | None = None,
) -> PlanningResult:
    """Create an analysis plan.

    `heuristic` is deterministic and default. `llm` requires a client and fails
    closed on invalid output. `auto` tries the client when provided and falls back
    to heuristic if the LLM response is missing or invalid.
    """

    if mode == "heuristic":
        return _heuristic_result(question, profile, fallback_reason=None)

    if mode not in {"auto", "llm"}:
        raise ValueError(f"Unknown planner mode: {mode}")

    if llm_client is None:
        if mode == "llm":
            raise ValueError("planner mode 'llm' requires an LLM client")
        return _heuristic_result(question, profile, fallback_reason="no_llm_client")

    try:
        raw = llm_client.complete(
            _build_prompt(question, profile),
            system=SYSTEM_PROMPT,
            temperature=0.0,
        )
        plan = _parse_json_object(raw)
        plan = attach_plan_dag(enrich_plan_with_extractions(plan, profile))
        checks = validate_llm_plan(plan, profile)
        if any(not c.passed and c.severity in {Severity.ERROR, Severity.CRITICAL} for c in checks):
            if mode == "llm":
                return PlanningResult(plan=plan, source="llm", checks=checks)
            reason = "; ".join(c.message for c in checks if not c.passed)
            return _heuristic_result(question, profile, fallback_reason=f"invalid_llm_plan: {reason}")
        checks.append(
            ValidationCheck(
                name="planner_source",
                severity=Severity.INFO,
                passed=True,
                message="Using LLM planner output",
                details={"source": "llm"},
            )
        )
        return PlanningResult(plan=plan, source="llm", checks=checks)
    except Exception as exc:  # noqa: BLE001 - planner fallback should record the exact failure
        if mode == "llm":
            raise
        return _heuristic_result(question, profile, fallback_reason=f"llm_error: {exc}")


def validate_llm_plan(plan: dict[str, Any], profile: DataProfile) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []

    required = {
        "version",
        "task_type",
        "tables",
        "columns",
        "aggregation_grain",
        "required_operations",
        "steps",
        "expected_result_columns",
        "expect_nonempty",
        "uses_limit",
    }
    missing = sorted(required.difference(plan))
    checks.append(
        ValidationCheck(
            name="llm_plan_required_fields",
            severity=Severity.ERROR if missing else Severity.INFO,
            passed=not missing,
            message="LLM plan declares required fields" if not missing else f"LLM plan missing fields: {missing}",
            details={"missing": missing},
        )
    )

    table_names = {table.name for table in profile.tables}
    plan_tables = plan.get("tables", [])
    unknown_tables = sorted(t for t in plan_tables if t not in table_names)
    checks.append(
        ValidationCheck(
            name="llm_plan_tables_grounded",
            severity=Severity.ERROR if unknown_tables or not plan_tables else Severity.INFO,
            passed=bool(plan_tables) and not unknown_tables,
            message="LLM plan tables are grounded in profile"
            if plan_tables and not unknown_tables
            else f"LLM plan has unknown or missing tables: {unknown_tables}",
            details={"tables": plan_tables, "available_tables": sorted(table_names)},
        )
    )

    known_columns: set[str] = set()
    for table_name in plan_tables:
        table = profile.table(table_name)
        if table:
            known_columns.update(column.name for column in table.columns)
    derived_columns = _derived_columns(plan)
    check_columns = [
        column
        for column in plan.get("columns", [])
        if column != "*" and column not in derived_columns
    ]
    unknown_columns = sorted(column for column in check_columns if column not in known_columns)
    checks.append(
        ValidationCheck(
            name="llm_plan_columns_grounded",
            severity=Severity.ERROR if unknown_columns else Severity.INFO,
            passed=not unknown_columns,
            message="LLM plan columns are grounded in profile"
            if not unknown_columns
            else f"LLM plan has unknown columns: {unknown_columns}",
            details={
                "columns": plan.get("columns", []),
                "available_columns": sorted(known_columns),
                "derived_columns": sorted(derived_columns),
            },
        )
    )

    unsupported_ops = sorted(
        op
        for op in {step.get("op") for step in plan.get("steps", [])}
        if op
        and op
        not in {
            "aggregate",
            "filter",
            "join",
            "profile_nulls",
            "rank",
            "window",
            "extract_field",
            "fit_regression",
            "fit_baseline_model",
            "predict",
            "write_submission",
        }
    )
    checks.append(
        ValidationCheck(
            name="llm_plan_supported_operations",
            severity=Severity.ERROR if unsupported_ops else Severity.INFO,
            passed=not unsupported_ops,
            message="LLM plan uses supported operations"
            if not unsupported_ops
            else f"LLM plan uses unsupported operations: {unsupported_ops}",
            details={"unsupported_ops": unsupported_ops},
        )
    )

    blocked_nodes = enforce_tool_policy(plan)
    checks.append(
        ValidationCheck(
            name="llm_plan_tool_policy_enforced",
            severity=Severity.ERROR if blocked_nodes else Severity.INFO,
            passed=not blocked_nodes,
            message="LLM plan is executable under local tool policy"
            if not blocked_nodes
            else "LLM plan contains blocked or unknown tool-policy nodes",
            details={"blocked_nodes": blocked_nodes},
        )
    )

    if plan.get("task_type") == "anomaly_detection":
        anomaly = plan.get("anomaly") or {}
        required_anomaly = {"time_column", "metric", "methods"}
        missing_anomaly = sorted(required_anomaly.difference(anomaly))
        method_set = set(anomaly.get("methods") or [])
        missing_methods = sorted({"rolling_baseline", "z_score", "percent_change", "lag_change"}.difference(method_set))
        group_by = anomaly.get("group_by") or []
        scalar_cols = [anomaly.get("time_column"), anomaly.get("metric")]
        unknown_scalar_cols = sorted(col for col in scalar_cols if col and col not in known_columns)
        unknown_group_cols = sorted(col for col in group_by if col not in known_columns)
        anomaly_ok = not missing_anomaly and not missing_methods and not unknown_scalar_cols and not unknown_group_cols
        checks.append(
            ValidationCheck(
                name="llm_plan_anomaly_contract",
                severity=Severity.ERROR if not anomaly_ok else Severity.INFO,
                passed=anomaly_ok,
                message="LLM anomaly plan declares scoring contract"
                if anomaly_ok
                else "LLM anomaly plan is missing required scoring contract fields",
                details={
                    "missing_fields": missing_anomaly,
                    "missing_methods": missing_methods,
                    "unknown_scalar_cols": unknown_scalar_cols,
                    "unknown_group_cols": unknown_group_cols,
                    "anomaly": anomaly,
                },
            )
        )
    return checks


def _heuristic_result(
    question: str,
    profile: DataProfile,
    *,
    fallback_reason: str | None,
) -> PlanningResult:
    plan = classify_and_plan(question, profile)
    plan = attach_plan_dag(enrich_plan_with_extractions(plan, profile))
    details = {"source": "heuristic"}
    if fallback_reason:
        details["fallback_reason"] = fallback_reason
    return PlanningResult(
        plan=plan,
        source="heuristic",
        checks=[
            ValidationCheck(
                name="planner_source",
                severity=Severity.WARNING if fallback_reason else Severity.INFO,
                passed=True,
                message="Using heuristic planner"
                if not fallback_reason
                else f"Using heuristic planner after fallback: {fallback_reason}",
                details=details,
            )
        ],
    )


def _build_prompt(question: str, profile: DataProfile) -> str:
    compact_profile = {
        "fingerprint": profile.fingerprint,
        "tables": [
            {
                "name": table.name,
                "row_count": table.row_count,
                "columns": [
                    {
                        "name": column.name,
                        "dtype": column.dtype,
                        "null_ratio": column.null_ratio,
                        "sample_values": column.sample_values[:5],
                        "numeric_mean": column.numeric_mean,
                        "is_unstructured_text": column.is_unstructured_text,
                    }
                    for column in table.columns
                ],
            }
            for table in profile.tables
        ],
    }
    return json.dumps(
        {
            "question": question,
            "profile": compact_profile,
            "plan_contract": {
                "version": 1,
                "task_type": "descriptive | data_quality | anomaly_detection | regression",
                "tables": ["table_name"],
                "columns": ["column_name"],
                "aggregation_grain": "global | group | monthly | row | column_level",
                "required_operations": ["filter", "aggregate"],
                "steps": [{"op": "aggregate"}],
                "expected_result_columns": ["result_column"],
                "expect_nonempty": True,
                "uses_limit": False,
            },
        },
        ensure_ascii=False,
    )


def _parse_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        payload = json.loads(match.group(0))
    if not isinstance(payload, dict):
        raise ValueError("LLM planner output must be a JSON object")
    return payload


def _derived_columns(plan: dict[str, Any]) -> set[str]:
    derived: set[str] = set()
    for step in plan.get("steps", []):
        alias = step.get("as")
        if step.get("op") == "extract_field" and alias:
            derived.add(alias)
    return derived
