"""Kaggle-style offline benchmark adapter.

The adapter treats examples/kaggle as a local competition sandbox: each task has
data files, a natural-language question, an evaluator, and optional competition
metadata. It does not require Kaggle credentials.
"""

from __future__ import annotations

from pathlib import Path

from data_agent_lab.benchmarks.base import BenchmarkStage, BenchmarkTask, TaskRunOutcome
from data_agent_lab.benchmarks.evaluators import evaluate_spec, load_json
from data_agent_lab.config import KAGGLE_EXAMPLES_DIR


class KaggleBenchmarkAdapter:
    name = "kaggle"
    stage = BenchmarkStage.KAGGLE

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or KAGGLE_EXAMPLES_DIR

    def list_tasks(
        self,
        *,
        tags: set[str] | None = None,
        subset: str | None = None,
    ) -> list[BenchmarkTask]:
        if not self.root.exists():
            return []

        tasks: list[BenchmarkTask] = []
        for competition_dir in sorted(self.root.iterdir()):
            if not competition_dir.is_dir():
                continue
            task_files = []
            if (competition_dir / "task.json").exists():
                task_files.append(competition_dir / "task.json")
            task_files.extend(sorted((competition_dir / "tasks").glob("*.json")))
            for task_file in task_files:
                spec = load_json(task_file)
                task = self._task_from_spec(competition_dir, task_file, spec, tags=tags, subset=subset)
                if task:
                    tasks.append(task)
        return tasks

    def _task_from_spec(
        self,
        competition_dir: Path,
        task_file: Path,
        spec: dict,
        *,
        tags: set[str] | None,
        subset: str | None,
    ) -> BenchmarkTask | None:
        if subset and spec.get("subset") != subset and competition_dir.name != subset:
            return None
        task_tags = frozenset(spec.get("tags", ["kaggle"]))
        if tags and not tags.intersection(task_tags):
            return None

        data_paths = tuple(str((competition_dir / rel).resolve()) for rel in spec.get("data_paths", []))
        return BenchmarkTask(
            task_id=spec.get("task_id", competition_dir.name),
            question=spec["question"],
            data_paths=data_paths,
            stage=self.stage,
            tags=task_tags,
            metadata={
                "adapter": self.name,
                "competition": spec.get("competition", competition_dir.name),
                "subset": spec.get("subset"),
                "metric": spec.get("metric"),
                "submission_format": spec.get("submission_format"),
                "evaluator": spec.get("evaluator", {}),
                "task_file": str(task_file.resolve()),
            },
        )

    def evaluate(self, task: BenchmarkTask, answer: str) -> tuple[bool, str]:
        return evaluate_spec(task.metadata.get("evaluator", {}), answer)

    def export_submission(self, outcomes: list[TaskRunOutcome]) -> list[dict[str, object]]:
        return [
            {
                "competition": o.metadata.get("competition"),
                "task_id": o.task_id,
                "trial": o.trial,
                "answer": o.answer,
                "passed": o.passed,
                "benchmark": "kaggle-offline",
            }
            for o in outcomes
        ]
