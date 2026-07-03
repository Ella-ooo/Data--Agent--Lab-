"""Anomaly detection diagnostics and validation checks."""

from __future__ import annotations

import math
from typing import Any

from data_agent_lab.validation.types import Severity, ValidationCheck


def _to_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        numeric = float(value)
        return numeric if math.isfinite(numeric) else None
    except (TypeError, ValueError):
        return None


def _compact_numeric_row(row: dict[str, Any]) -> dict[str, Any]:
    compact: dict[str, Any] = {}
    for key, value in row.items():
        numeric = _to_float(value)
        if numeric is not None:
            compact[key] = round(numeric, 6)
        elif value is None or isinstance(value, str | bool):
            compact[key] = value
        else:
            compact[key] = str(value)
    return compact


def _json_safe_values(values: list[Any]) -> list[Any]:
    safe: list[Any] = []
    for value in values:
        if value is None or isinstance(value, str | int | float | bool):
            safe.append(value)
        else:
            safe.append(str(value))
    return safe


def build_anomaly_diagnostics(
    plan: dict[str, Any],
    rows: list[dict],
    *,
    row_count: int,
    z_score_threshold: float = 2.0,
    percent_change_threshold: float = 0.5,
) -> dict[str, Any]:
    cfg = plan.get("anomaly", {})
    group_by = list(cfg.get("group_by", []))
    methods = list(cfg.get("methods", []))
    top = rows[0] if rows else {}
    z_score = _to_float(top.get("z_score"))
    percent_change = _to_float(top.get("percent_change"))
    abs_change = _to_float(top.get("abs_change"))
    anomaly_score = _to_float(top.get("anomaly_score"))

    group_values: dict[str, list[Any]] = {}
    for col in group_by:
        values = sorted({row.get(col) for row in rows if row.get(col) is not None}, key=str)
        group_values[col] = _json_safe_values(values)

    triggered: list[str] = []
    if z_score is not None and abs(z_score) >= z_score_threshold:
        triggered.append("z_score")
    if percent_change is not None and abs(percent_change) >= percent_change_threshold:
        triggered.append("percent_change")
    if abs_change is not None and abs_change > 0:
        triggered.append("lag_change")

    return {
        "task_type": plan.get("task_type"),
        "time_column": cfg.get("time_column"),
        "metric": cfg.get("metric"),
        "group_by": group_by,
        "grouped": bool(group_by),
        "baseline_window": int(cfg.get("baseline_window", 3)),
        "methods": methods,
        "rows_scored": row_count,
        "preview_rows": len(rows),
        "group_values_in_preview": group_values,
        "thresholds": {
            "z_score": z_score_threshold,
            "percent_change": percent_change_threshold,
        },
        "top_anomaly": _compact_numeric_row(top) if top else None,
        "top_anomaly_metrics": {
            "abs_change": round(abs_change, 6) if abs_change is not None else None,
            "percent_change": round(percent_change, 6) if percent_change is not None else None,
            "z_score": round(z_score, 6) if z_score is not None else None,
            "anomaly_score": round(anomaly_score, 6) if anomaly_score is not None else None,
            "triggered_methods": triggered,
        },
    }


def validate_anomaly_diagnostics(diagnostics: dict[str, Any]) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    row_count = int(diagnostics.get("rows_scored") or 0)
    checks.append(
        ValidationCheck(
            "anomaly_rows_scored",
            Severity.ERROR if row_count == 0 else Severity.INFO,
            row_count > 0,
            f"Anomaly scoring produced {row_count} rows",
            {"rows_scored": row_count},
        )
    )

    methods = set(diagnostics.get("methods") or [])
    required_methods = {"rolling_baseline", "z_score", "percent_change", "lag_change"}
    missing = sorted(required_methods.difference(methods))
    checks.append(
        ValidationCheck(
            "anomaly_methods_declared",
            Severity.ERROR if missing else Severity.INFO,
            not missing,
            "Anomaly plan declares expected scoring methods"
            if not missing
            else f"Anomaly plan missing scoring methods: {missing}",
            {"methods": sorted(methods), "missing": missing},
        )
    )

    metrics = diagnostics.get("top_anomaly_metrics") or {}
    score = _to_float(metrics.get("anomaly_score"))
    score_ok = score is not None and score > 0
    checks.append(
        ValidationCheck(
            "anomaly_top_score",
            Severity.WARNING if not score_ok else Severity.INFO,
            score_ok,
            f"Top anomaly score={score}" if score is not None else "Top anomaly score is missing",
            metrics,
        )
    )

    grouped = bool(diagnostics.get("grouped"))
    group_by = diagnostics.get("group_by") or []
    checks.append(
        ValidationCheck(
            "anomaly_grouping",
            Severity.INFO,
            True,
            f"Grouped anomaly by {group_by}" if grouped else "Ungrouped anomaly scoring",
            {
                "grouped": grouped,
                "group_by": group_by,
                "group_values_in_preview": diagnostics.get("group_values_in_preview", {}),
            },
        )
    )
    return checks
