"""Reproducibility artifacts for analysis runs."""

from __future__ import annotations

import json
import sys
from importlib import metadata
from pathlib import Path
from typing import Any


RUNTIME_PACKAGES = [
    "duckdb",
    "pandas",
    "statsmodels",
    "scikit-learn",
    "matplotlib",
    "plotly",
    "streamlit",
    "langgraph",
]


def _version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def dependency_lock_payload() -> dict[str, Any]:
    return {
        "python": sys.version.split()[0],
        "packages": {package: _version(package) for package in RUNTIME_PACKAGES},
    }


def write_reproducibility_artifacts(
    run_root: Path,
    *,
    question: str,
    data_path: Path,
    planner_mode: str,
    orchestrator: str,
) -> dict[str, str]:
    repro_dir = run_root / "reproducibility"
    repro_dir.mkdir(parents=True, exist_ok=True)

    lock_path = repro_dir / "dependency_lock.json"
    lock_path.write_text(json.dumps(dependency_lock_payload(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    docker_meta = {
        "base_image": f"python:{sys.version_info.major}.{sys.version_info.minor}-slim",
        "install": "pip install -e '.[dev,ui,ml,graph]'",
        "run_command": (
            "dal analyze "
            f"--planner {planner_mode} --orchestrator {orchestrator} "
            f"--question {json.dumps(question)} --data {json.dumps(str(data_path))}"
        ),
        "notes": [
            "This is metadata, not a built image.",
            "Mount the project root and data path before rerunning.",
        ],
    }
    docker_meta_path = repro_dir / "docker_metadata.json"
    docker_meta_path.write_text(json.dumps(docker_meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    notebook = {
        "cells": [
            {
                "cell_type": "markdown",
                "metadata": {},
                "source": [
                    "# Data-Agent-Lab Reproducibility Notebook\n",
                    "\n",
                    f"Question: `{question}`\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "from pathlib import Path\n",
                    "from data_agent_lab.agents.pipeline import analyze\n",
                    f"result = analyze({question!r}, Path({str(data_path)!r}), planner_mode={planner_mode!r}, orchestrator={orchestrator!r})\n",
                    "print(result.status)\n",
                    "print(result.answer)\n",
                    "print(result.run_root)\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "import json\n",
                    "from pathlib import Path\n",
                    "manifest = json.loads((Path(result.run_root) / 'artifact_manifest.json').read_text())\n",
                    "manifest\n",
                ],
            },
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "pygments_lexer": "ipython3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    notebook_path = repro_dir / "reproduce.ipynb"
    notebook_path.write_text(json.dumps(notebook, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {
        "dependency_lock": str(lock_path),
        "docker_metadata": str(docker_meta_path),
        "notebook": str(notebook_path),
    }
