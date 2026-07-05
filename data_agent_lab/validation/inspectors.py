"""Deterministic blind inspector for plan/code/result consistency."""

from __future__ import annotations

import re
from typing import Any

from data_agent_lab.validation.types import Severity, ValidationCheck


READ_ONLY_SQL_PATTERN = re.compile(r"\b(insert|update|delete|drop|alter|create\s+table|truncate)\b", re.I)


def build_blind_inspection(
    *,
    question: str,
    plan: dict[str, Any],
    sql: str,
    preview: list[dict[str, Any]],
    answer: str,
    validation_log: dict[str, Any],
) -> dict[str, Any]:
    expected_columns = set(plan.get("expected_result_columns") or [])
    preview_columns = set(preview[0].keys()) if preview else set()
    destructive_sql = bool(sql and READ_ONLY_SQL_PATTERN.search(sql))
    unsupported_checks = [
        check for check in validation_log.get("checks", []) if not check.get("passed") and check.get("severity") in {"error", "critical"}
    ]
    answer_terms = [term for term in re.findall(r"[A-Za-z0-9_]{3,}", answer or "") if not term.isdigit()]
    preview_blob = " ".join(str(value) for row in preview[:10] for value in row.values()).lower()
    supported_terms = [term for term in answer_terms if term.lower() in preview_blob]

    return {
        "question": question,
        "task_type": plan.get("task_type"),
        "read_only_sql": not destructive_sql,
        "result_nonempty": bool(preview),
        "expected_columns_declared": bool(expected_columns),
        "expected_columns_seen": sorted(expected_columns.intersection(preview_columns)),
        "missing_expected_columns": sorted(expected_columns.difference(preview_columns)),
        "blocking_validation_failures": len(unsupported_checks),
        "answer_terms_supported": supported_terms,
        "answer_support_ratio": round(len(supported_terms) / len(answer_terms), 4) if answer_terms else 1.0,
    }


def validate_blind_inspection(inspection: dict[str, Any]) -> list[ValidationCheck]:
    checks = [
        ValidationCheck(
            name="blind_sql_read_only",
            severity=Severity.ERROR if not inspection.get("read_only_sql") else Severity.INFO,
            passed=bool(inspection.get("read_only_sql")),
            message="Blind inspector found read-only SQL" if inspection.get("read_only_sql") else "Blind inspector found destructive SQL",
            details={"read_only_sql": inspection.get("read_only_sql")},
        ),
        ValidationCheck(
            name="blind_result_nonempty",
            severity=Severity.WARNING if not inspection.get("result_nonempty") else Severity.INFO,
            passed=bool(inspection.get("result_nonempty")),
            message="Blind inspector found nonempty result" if inspection.get("result_nonempty") else "Blind inspector found empty result",
            details={"result_nonempty": inspection.get("result_nonempty")},
        ),
        ValidationCheck(
            name="blind_validation_failures",
            severity=Severity.ERROR if inspection.get("blocking_validation_failures") else Severity.INFO,
            passed=not inspection.get("blocking_validation_failures"),
            message="Blind inspector found no blocking validation failures"
            if not inspection.get("blocking_validation_failures")
            else "Blind inspector found blocking validation failures",
            details={"blocking_validation_failures": inspection.get("blocking_validation_failures")},
        ),
    ]
    return checks
