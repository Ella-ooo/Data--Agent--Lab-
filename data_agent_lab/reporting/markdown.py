"""Markdown report generation."""

from __future__ import annotations

from typing import Any


def render_report(
    *,
    question: str,
    plan: dict[str, Any],
    sql: str,
    answer: str,
    validation_log: dict[str, Any],
    preview: list[dict],
    caveats: list[str],
    clarification: dict[str, Any] | None = None,
) -> str:
    lines = [
        "# Data-Agent-Lab Report",
        "",
        "## Question",
        question,
        "",
        "## Answer",
        answer,
        "",
        "## Method",
        f"- Task type: `{plan.get('task_type')}`",
        f"- Aggregation grain: `{plan.get('aggregation_grain')}`",
        f"- Tables: {', '.join(plan.get('tables', []))}",
        "",
        "## SQL",
        "```sql",
        sql.strip(),
        "```",
        "",
        "## Result Preview",
    ]
    if preview:
        cols = list(preview[0].keys())
        lines.append("| " + " | ".join(cols) + " |")
        lines.append("| " + " | ".join("---" for _ in cols) + " |")
        for row in preview[:10]:
            lines.append("| " + " | ".join(str(row.get(c, "")) for c in cols) + " |")
    else:
        lines.append("_No preview rows._")

    if plan.get("task_type") == "anomaly_detection":
        cfg = plan.get("anomaly", {})
        top = preview[0] if preview else {}
        lines.extend(
            [
                "",
                "## Anomaly Diagnostics",
                f"- Methods: {', '.join(cfg.get('methods', []))}",
                f"- Baseline window: `{cfg.get('baseline_window')}` previous rows",
                f"- Group by: {', '.join(cfg.get('group_by', [])) or '_none_'}",
                f"- Top anomaly score: `{top.get('anomaly_score')}`",
                f"- Top z-score: `{top.get('z_score')}`",
                f"- Top percent_change: `{top.get('percent_change')}`",
            ]
        )

    if plan.get("task_type") == "ml_baseline":
        cfg = plan.get("ml", {})
        lines.extend(
            [
                "",
                "## ML Baseline",
                f"- Target: `{cfg.get('target')}`",
                f"- ID column: `{cfg.get('id_column')}`",
                f"- Features: {', '.join(cfg.get('features', [])) or '_none_'}",
                "- Artifacts: `outputs/submission.csv`, `outputs/ml_metrics.json`, `outputs/feature_importance.csv`",
            ]
        )

    lines.extend(["", "## Validation Summary", f"- Worst severity: `{validation_log.get('worst_severity')}`"])
    for check in validation_log.get("checks", []):
        status = "pass" if check.get("passed") else "FAIL"
        lines.append(f"- [{status}] {check.get('name')}: {check.get('message')}")

    if clarification:
        prompts = clarification.get("prompts", [])
        assumptions = clarification.get("assumptions", [])
        lines.extend(
            [
                "",
                "## Clarification",
                f"- Needs clarification: `{clarification.get('needs_clarification')}`",
                f"- Prompt count: `{len(prompts)}`",
            ]
        )
        if prompts:
            for prompt in prompts:
                lines.extend(
                    [
                        f"- `{prompt.get('id')}`: {prompt.get('question')}",
                        f"  - Reason: {prompt.get('reason')}",
                    ]
                )
        if assumptions:
            lines.append("- Assumptions:")
            for assumption in assumptions:
                lines.append(f"  - {assumption}")

    if caveats:
        lines.extend(["", "## Caveats"])
        for c in caveats:
            lines.append(f"- {c}")

    lines.extend(["", "## Evidence", "_Computed facts above; interpretation kept minimal._", ""])
    return "\n".join(lines)
