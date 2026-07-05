"""Clarification diagnostics for ambiguous analysis requests."""

from __future__ import annotations

from typing import Any

from data_agent_lab.catalog.schema import DataProfile
from data_agent_lab.validation.types import Severity, ValidationCheck


def build_clarification_diagnostics(question: str, profile: DataProfile, plan: dict[str, Any]) -> dict[str, Any]:
    q = question.lower()
    prompts: list[dict[str, str]] = []
    assumptions: list[str] = []

    if plan.get("task_type") in {"descriptive", "anomaly_detection"}:
        has_time_col = any(
            any(term in col.name.lower() for term in ("date", "month", "period", "time"))
            for table in profile.tables
            for col in table.columns
        )
        if any(term in q for term in ("monthly", "month", "trend", "over time")) and not has_time_col:
            prompts.append(
                {
                    "id": "missing_time_column",
                    "question": "Which column should define the time period for this analysis?",
                    "reason": "The user requested a time-based analysis but no obvious time column was profiled.",
                }
            )

    if plan.get("task_type") == "ml_baseline":
        target = (plan.get("ml") or {}).get("target")
        if not target:
            prompts.append(
                {
                    "id": "missing_ml_target",
                    "question": "Which column should be predicted?",
                    "reason": "A model/submission task requires a target column.",
                }
            )

    if plan.get("aggregation_grain") == "group" and len(plan.get("columns", [])) <= 1:
        prompts.append(
            {
                "id": "unclear_grouping",
                "question": "Which grouping column should define the comparison?",
                "reason": "The plan requires grouped analysis but does not clearly identify a grouping column.",
            }
        )

    if not prompts:
        assumptions.append("No blocking clarification needed; using profiled schema and deterministic planning assumptions.")

    return {
        "needs_clarification": bool(prompts),
        "prompt_count": len(prompts),
        "prompts": prompts,
        "assumptions": assumptions,
    }


def validate_clarification_diagnostics(diagnostics: dict[str, Any]) -> list[ValidationCheck]:
    needs = bool(diagnostics.get("needs_clarification"))
    return [
        ValidationCheck(
            name="clarification_needed",
            severity=Severity.WARNING if needs else Severity.INFO,
            passed=not needs,
            message="Clarification prompts generated" if needs else "No blocking clarification needed",
            details=diagnostics,
        )
    ]
