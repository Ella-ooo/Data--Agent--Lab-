"""Plan semantics engine: grain and operation verification."""

from __future__ import annotations

from typing import Any

from data_agent_lab.validation.types import Severity, ValidationCheck


def verify_plan_semantics(plan: dict[str, Any]) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []

    grain = plan.get("aggregation_grain", "unknown")
    if plan.get("task_type") == "descriptive" and grain == "nested_average":
        checks.append(
            ValidationCheck(
                name="grain_no_nested_average",
                severity=Severity.ERROR,
                passed=False,
                message="Nested average-of-averages plan is not allowed for global aggregate questions",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="grain_no_nested_average",
                severity=Severity.INFO,
                passed=True,
                message=f"Aggregation grain '{grain}' accepted",
            )
        )

    if plan.get("uses_limit") and not plan.get("limit_justification"):
        checks.append(
            ValidationCheck(
                name="limit_justification",
                severity=Severity.ERROR,
                passed=False,
                message="LIMIT used without explicit sampling justification",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="limit_justification",
                severity=Severity.INFO,
                passed=True,
                message="No unjustified LIMIT",
            )
        )

    required_ops = plan.get("required_operations", [])
    planned_ops = {step.get("op") for step in plan.get("steps", [])}
    missing = [op for op in required_ops if op not in planned_ops]
    if missing:
        checks.append(
            ValidationCheck(
                name="operation_completeness",
                severity=Severity.ERROR,
                passed=False,
                message=f"Missing required operations: {missing}",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="operation_completeness",
                severity=Severity.INFO,
                passed=True,
                message="All required operations present",
            )
        )

    expected_columns = plan.get("expected_result_columns", [])
    if not expected_columns and plan.get("task_type") != "data_quality":
        checks.append(
            ValidationCheck(
                name="result_shape_contract",
                severity=Severity.WARNING,
                passed=False,
                message="Expected result columns not declared",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="result_shape_contract",
                severity=Severity.INFO,
                passed=True,
                message="Result shape contract declared",
            )
        )

    dag = plan.get("dag") or {}
    nodes = dag.get("nodes") or []
    policy = plan.get("tool_policy") or {}
    missing_policy = [node.get("id") for node in nodes if node.get("id") not in policy]
    blocked_tools = [node_id for node_id, item in policy.items() if item.get("tool") == "unknown" or item.get("mode") == "blocked"]
    dag_ok = bool(nodes) and not missing_policy and not blocked_tools
    checks.append(
        ValidationCheck(
            name="plan_dag_tool_policy",
            severity=Severity.ERROR if not dag_ok else Severity.INFO,
            passed=dag_ok,
            message="Plan DAG has tool policy for every node"
            if dag_ok
            else "Plan DAG is missing executable tool policy",
            details={
                "node_count": len(nodes),
                "missing_policy": missing_policy,
                "blocked_tools": blocked_tools,
            },
        )
    )

    requires_extraction = "extract_field" in required_ops or any(
        step.get("op") == "extract_field" for step in plan.get("steps", [])
    )
    extraction_steps = plan.get("extraction_steps", [])
    if requires_extraction and not extraction_steps:
        checks.append(
            ValidationCheck(
                name="field_extraction_strategy",
                severity=Severity.ERROR,
                passed=False,
                message="Field extraction required but no extraction strategy declared",
            )
        )
    elif requires_extraction:
        weak = [step for step in extraction_steps if float(step.get("sample_validation_rate", 0.0)) < 0.8]
        checks.append(
            ValidationCheck(
                name="field_extraction_strategy",
                severity=Severity.ERROR if weak else Severity.INFO,
                passed=not weak,
                message="Field extraction strategy accepted" if not weak else "Field extraction sample validation rate below threshold",
                details={"extraction_steps": extraction_steps, "weak_steps": weak},
            )
        )

    return checks
