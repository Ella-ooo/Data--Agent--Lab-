"""Checkpoint helpers for inspectable/resumable runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def load_run_summary(run_root: Path) -> dict[str, Any]:
    meta = read_json(run_root / "meta.json", {})
    manifest = read_json(run_root / "artifact_manifest.json", {})
    trace = read_json(run_root / "orchestration" / "trace.json", {})
    validation = read_json(run_root / "validation" / "validation_log.json", {})
    data_manifest = read_json(run_root / "input" / "data_manifest.json", {})
    question_path = run_root / "input" / "question.txt"
    question = question_path.read_text(encoding="utf-8") if question_path.exists() else ""
    checkpoints = sorted(
        path for path in (run_root / "checkpoints").glob("*.json") if path.name != "index.json"
    )

    return {
        "run_id": meta.get("run_id", run_root.name),
        "root": str(run_root),
        "status": _status_from_trace(trace, meta),
        "question": question,
        "data_path": data_manifest.get("data_path"),
        "planner_mode": data_manifest.get("planner_mode"),
        "orchestrator": meta.get("orchestrator") or data_manifest.get("orchestrator"),
        "revision_count": meta.get("revision_count"),
        "worst_severity": validation.get("worst_severity"),
        "validation_passed": validation.get("passed"),
        "checkpoint_count": len(checkpoints),
        "checkpoints": [str(path) for path in checkpoints],
        "artifacts": manifest.get("artifacts", []),
        "trace_nodes": [node.get("node") for node in trace.get("nodes", [])],
    }


def _status_from_trace(trace: dict[str, Any], meta: dict[str, Any]) -> str | None:
    if meta.get("status"):
        return meta["status"]
    for node in reversed(trace.get("nodes", [])):
        if node.get("node") == "finalize_report":
            return node.get("details", {}).get("status")
    return None
