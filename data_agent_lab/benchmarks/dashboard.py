"""Benchmark dashboard artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from data_agent_lab.benchmarks.base import BenchmarkReport


def build_dashboard_payload(report: BenchmarkReport) -> dict[str, Any]:
    latencies = [o.latency_ms for o in report.outcomes if o.latency_ms is not None]
    failures = [o for o in report.outcomes if not o.passed]
    by_stage: dict[str, dict[str, int]] = {}
    for outcome in report.outcomes:
        stage = str(outcome.metadata.get("stage", "unknown"))
        bucket = by_stage.setdefault(stage, {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(outcome.passed)

    return {
        "adapter": report.adapter,
        "agent": report.agent,
        "trials": report.trials,
        "total_runs": report.total_runs,
        "passed_runs": report.passed_runs,
        "pass_rate": report.pass_rate,
        "latency_ms": {
            "min": round(min(latencies), 3) if latencies else None,
            "max": round(max(latencies), 3) if latencies else None,
            "avg": round(sum(latencies) / len(latencies), 3) if latencies else None,
        },
        "by_task": [
            {"task_id": task_id, "pass_rate": rate}
            for task_id, rate in sorted(report.task_pass_rates.items())
        ],
        "by_stage": [
            {
                "stage": stage,
                "passed": values["passed"],
                "total": values["total"],
                "pass_rate": values["passed"] / values["total"] if values["total"] else 0.0,
            }
            for stage, values in sorted(by_stage.items())
        ],
        "failures": [
            {
                "task_id": outcome.task_id,
                "trial": outcome.trial,
                "reason": outcome.reason,
                "answer": outcome.answer,
            }
            for outcome in failures[:50]
        ],
    }


def write_dashboard(report: BenchmarkReport, output_dir: Path) -> dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = build_dashboard_payload(report)
    json_path = output_dir / "dashboard.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    rows = "\n".join(
        f"<tr><td>{item['task_id']}</td><td>{item['pass_rate']:.1%}</td></tr>"
        for item in payload["by_task"]
    )
    failures = "\n".join(
        f"<li><strong>{item['task_id']}</strong>: {item['reason']}</li>"
        for item in payload["failures"]
    )
    html_path = output_dir / "dashboard.html"
    html_path.write_text(
        (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<title>Data-Agent-Lab Benchmark Dashboard</title>"
            "<style>body{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;margin:32px;}"
            "table{border-collapse:collapse;width:100%;}td,th{border:1px solid #ddd;padding:8px;}"
            ".metric{display:inline-block;margin:0 16px 16px 0;padding:12px 16px;border:1px solid #ddd;border-radius:8px;}"
            "</style></head><body>"
            f"<h1>{report.adapter} / {report.agent}</h1>"
            f"<div class='metric'><b>Pass rate</b><br>{report.pass_rate:.1%}</div>"
            f"<div class='metric'><b>Runs</b><br>{report.passed_runs}/{report.total_runs}</div>"
            f"<div class='metric'><b>Avg latency</b><br>{payload['latency_ms']['avg']} ms</div>"
            "<h2>Per-task pass rate</h2><table><thead><tr><th>Task</th><th>Pass rate</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>"
            "<h2>Failures</h2>"
            f"<ul>{failures or '<li>None</li>'}</ul>"
            "</body></html>"
        ),
        encoding="utf-8",
    )
    return {"dashboard_json": str(json_path), "dashboard_html": str(html_path)}
