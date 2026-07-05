"""Local runtime configuration helpers."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_TASKS_DIR = PROJECT_ROOT / "tests" / "golden"
KAGGLE_EXAMPLES_DIR = PROJECT_ROOT / "examples" / "kaggle"
RUNS_DIR = PROJECT_ROOT / "runs"
DEFAULT_BENCH_OUTPUT_DIR = RUNS_DIR / "benchmarks"


def load_env_files(start_dir: Path | None = None) -> list[Path]:
    """Load simple KEY=VALUE pairs from local env files without overriding env vars."""

    root = (start_dir or Path.cwd()).resolve()
    loaded: list[Path] = []
    for path in _candidate_env_files(root):
        if not path.exists() or not path.is_file():
            continue
        _load_env_file(path)
        loaded.append(path)
    return loaded


def normalize_llm_base_urls() -> None:
    """Apply provider-specific base URL fixes for common OpenAI-compatible gateways."""

    for key in ("DAL_LLM_BASE_URL", "OPENAI_BASE_URL"):
        value = os.getenv(key)
        if not value:
            continue
        normalized = normalize_llm_base_url(value)
        if normalized != value:
            os.environ[key] = normalized


def normalize_llm_base_url(value: str) -> str:
    url = value.strip().rstrip("/")
    if url in {"https://openrouter.icu", "https://www.openrouter.icu", "https://rehdasu.cn"}:
        return f"{url}/v1"
    return url


def _candidate_env_files(root: Path) -> list[Path]:
    return [
        root / ".env",
        root / ".env.local",
        Path.home() / ".data-agent-lab.env",
    ]


def _load_env_file(path: Path) -> None:
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line.removeprefix("export ").strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = _strip_env_value(value.strip())


def _strip_env_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value
