"""Restricted Python execution for reproducible pandas snippets."""

from __future__ import annotations

import contextlib
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


FORBIDDEN_IMPORTS = {
    "os",
    "sys",
    "subprocess",
    "socket",
    "shutil",
    "pathlib",
    "requests",
    "urllib",
    "http",
}

SAFE_BUILTINS = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "float": float,
    "int": int,
    "len": len,
    "list": list,
    "max": max,
    "min": min,
    "print": print,
    "range": range,
    "round": round,
    "set": set,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
}


@dataclass
class PythonSandboxResult:
    stdout: str
    stderr: str
    namespace_summary: dict[str, str]
    error: str | None = None


def _safe_import(name: str, globals_: dict | None = None, locals_: dict | None = None, fromlist=(), level: int = 0):
    root = name.split(".", 1)[0]
    if root in FORBIDDEN_IMPORTS:
        raise ImportError(f"Import blocked by sandbox policy: {name}")
    if root == "pandas":
        return pd
    raise ImportError(f"Import not allowed by sandbox policy: {name}")


def _summarize_namespace(namespace: dict[str, Any]) -> dict[str, str]:
    summary: dict[str, str] = {}
    for key, value in namespace.items():
        if key.startswith("__") or key in {"pd"}:
            continue
        if isinstance(value, pd.DataFrame):
            summary[key] = f"DataFrame{tuple(value.shape)}"
        elif isinstance(value, pd.Series):
            summary[key] = f"Series{tuple(value.shape)}"
        elif isinstance(value, (str, int, float, bool, list, tuple, dict)):
            summary[key] = type(value).__name__
    return summary


def run_python_sandbox(
    code: str,
    *,
    globals_extra: dict[str, Any] | None = None,
    output_path: Path | None = None,
) -> PythonSandboxResult:
    stdout = io.StringIO()
    stderr = io.StringIO()
    builtins = {**SAFE_BUILTINS, "__import__": _safe_import}
    namespace: dict[str, Any] = {
        "__builtins__": builtins,
        "pd": pd,
    }
    if globals_extra:
        namespace.update(globals_extra)

    try:
        compiled = compile(code, "<data-agent-lab-sandbox>", "exec")
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            exec(compiled, namespace, namespace)  # noqa: S102 - intentional restricted sandbox
    except Exception as exc:  # noqa: BLE001 - execution errors are returned as validation evidence
        result = PythonSandboxResult(
            stdout=stdout.getvalue(),
            stderr=stderr.getvalue(),
            namespace_summary=_summarize_namespace(namespace),
            error=str(exc),
        )
    else:
        result = PythonSandboxResult(
            stdout=stdout.getvalue(),
            stderr=stderr.getvalue(),
            namespace_summary=_summarize_namespace(namespace),
        )

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "namespace_summary": result.namespace_summary,
            "error": result.error,
        }
        output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result
