"""Schema linking diagnostics for multi-table tasks."""

from __future__ import annotations

from typing import Any

from data_agent_lab.catalog.schema import DataProfile, TableProfile


def _column_kind(dtype: str) -> str:
    upper = dtype.upper()
    if "CHAR" in upper or "VARCHAR" in upper:
        return "text"
    if any(k in upper for k in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "BIGINT")):
        return "numeric"
    return "other"


def _score_pair(left: TableProfile, right: TableProfile, left_col, right_col) -> float:
    score = 0.0
    if left_col.name == right_col.name:
        score += 0.6
    if left_col.name.lower().replace("_id", "") == right_col.name.lower().replace("_id", ""):
        score += 0.2
    if _column_kind(left_col.dtype) == _column_kind(right_col.dtype):
        score += 0.1
    if left_col.name in left.candidate_primary_keys or right_col.name in right.candidate_primary_keys:
        score += 0.1
    return round(min(score, 1.0), 4)


def build_schema_linking_diagnostics(profile: DataProfile) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    tables = profile.tables
    for i, left in enumerate(tables):
        for right in tables[i + 1:]:
            for left_col in left.columns:
                for right_col in right.columns:
                    score = _score_pair(left, right, left_col, right_col)
                    if score <= 0.0:
                        continue
                    candidates.append(
                        {
                            "left_table": left.name,
                            "left_column": left_col.name,
                            "right_table": right.name,
                            "right_column": right_col.name,
                            "score": score,
                            "left_dtype": left_col.dtype,
                            "right_dtype": right_col.dtype,
                        }
                    )
    candidates.sort(key=lambda item: item["score"], reverse=True)
    return {
        "table_count": len(tables),
        "candidate_count": len(candidates),
        "top_candidates": candidates[:20],
    }
