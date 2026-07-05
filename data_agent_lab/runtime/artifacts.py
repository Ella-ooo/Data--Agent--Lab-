"""Run directory and artifact management."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from data_agent_lab.config import RUNS_DIR


@dataclass
class RunContext:
    run_id: str
    root: Path
    revision_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(cls, runs_dir: Path | None = None) -> RunContext:
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        root = (runs_dir or RUNS_DIR) / run_id
        for sub in (
            "input",
            "catalog",
            "plan",
            "code",
            "outputs",
            "outputs/figures",
            "validation",
            "checkpoints",
            "report",
            "evaluator",
            "reproducibility",
        ):
            (root / sub).mkdir(parents=True, exist_ok=True)
        return cls(run_id=run_id, root=root)

    def path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    def write_json(self, rel_path: str, payload: dict[str, Any]) -> Path:
        target = self.path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return target

    def write_text(self, rel_path: str, content: str) -> Path:
        target = self.path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def append_ledger(self, event: dict[str, Any]) -> None:
        ledger_path = self.path("ledger.json")
        if ledger_path.exists():
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        else:
            ledger = {"events": []}
        event = {**event, "ts": datetime.now(timezone.utc).isoformat()}
        ledger["events"].append(event)
        ledger_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def finalize_meta(self, **extra: Any) -> None:
        payload = {
            "run_id": self.run_id,
            "revision_count": self.revision_count,
            **self.metadata,
            **extra,
        }
        self.write_json("meta.json", payload)

    def write_checkpoint(self, node: str, payload: dict[str, Any]) -> Path:
        index_path = self.path("checkpoints", "index.json")
        index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {"checkpoints": []}
        seq = len(index["checkpoints"]) + 1
        checkpoint_path = self.path("checkpoints", f"{seq:02d}_{node}.json")
        checkpoint_payload = {
            "seq": seq,
            "run_id": self.run_id,
            "node": node,
            "revision_count": self.revision_count,
            "payload": payload,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        checkpoint_path.write_text(
            json.dumps(checkpoint_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        index["checkpoints"].append(
            {
                "seq": seq,
                "node": node,
                "path": str(checkpoint_path.relative_to(self.root)),
                "ts": checkpoint_payload["ts"],
            }
        )
        index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return checkpoint_path

    def write_artifact_manifest(self) -> Path:
        artifacts = [
            ("question", "input/question.txt"),
            ("data_manifest", "input/data_manifest.json"),
            ("catalog", "catalog/catalog.json"),
            ("profile", "catalog/profile.json"),
            ("schema_linking", "catalog/schema_linking.json"),
            ("final_plan", "plan/plan.final.json"),
            ("plan_semantics", "plan/plan_semantics.json"),
            ("sql", "code/queries.sql"),
            ("model_py", "code/model.py"),
            ("result_csv", "outputs/result.csv"),
            ("submission_csv", "outputs/submission.csv"),
            ("ml_metrics", "outputs/ml_metrics.json"),
            ("feature_importance_csv", "outputs/feature_importance.csv"),
            ("python_sandbox_log", "outputs/python_sandbox_log.json"),
            ("figure_manifest", "outputs/figure_manifest.json"),
            ("figure_claim_consistency", "outputs/figures/figure_claim_consistency.json"),
            ("anomaly_plotly", "outputs/figures/anomaly_scores_plotly.html"),
            ("regression_plotly", "outputs/figures/regression_coefficients_plotly.html"),
            ("ml_plotly", "outputs/figures/ml_predictions_plotly.html"),
            ("anomaly_diagnostics", "outputs/anomaly_diagnostics.json"),
            ("regression_diagnostics", "outputs/regression_diagnostics.json"),
            ("validation_log", "validation/validation_log.json"),
            ("orchestration_trace", "orchestration/trace.json"),
            ("checkpoint_index", "checkpoints/index.json"),
            ("report_md", "report/report.md"),
            ("report_html", "report/report.html"),
            ("evaluator_py", "evaluator/test_task.py"),
            ("evaluator_json", "evaluator/evaluator.json"),
            ("dependency_lock", "reproducibility/dependency_lock.json"),
            ("docker_metadata", "reproducibility/docker_metadata.json"),
            ("repro_notebook", "reproducibility/reproduce.ipynb"),
            ("blind_inspector", "validation/blind_inspector.json"),
            ("clarification", "validation/clarification.json"),
            ("ledger", "ledger.json"),
            ("meta", "meta.json"),
        ]
        payload = {
            "run_id": self.run_id,
            "root": str(self.root),
            "artifacts": [
                {
                    "name": name,
                    "path": rel_path,
                    "exists": self.path(rel_path).exists(),
                    "bytes": self.path(rel_path).stat().st_size if self.path(rel_path).exists() else 0,
                }
                for name, rel_path in artifacts
            ],
        }
        return self.write_json("artifact_manifest.json", payload)
