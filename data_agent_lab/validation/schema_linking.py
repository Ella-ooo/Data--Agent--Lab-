"""Schema linking diagnostics for multi-table tasks."""

from __future__ import annotations

import re
from typing import Any

import duckdb

from data_agent_lab.catalog.schema import ColumnProfile, DataProfile, TableProfile


def _column_kind(dtype: str) -> str:
    upper = dtype.upper()
    if "CHAR" in upper or "VARCHAR" in upper:
        return "text"
    if any(k in upper for k in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "BIGINT")):
        return "numeric"
    return "other"


def _normalized_name(name: str) -> str:
    lowered = name.lower()
    for suffix in ("_id", "_key", "id", "key"):
        if lowered.endswith(suffix) and len(lowered) > len(suffix):
            lowered = lowered[: -len(suffix)]
            break
    return re.sub(r"[^a-z0-9]+", "", lowered)


def _normalize_value(value: object) -> str:
    text = str(value).strip().lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _base_score(left: TableProfile, right: TableProfile, left_col: ColumnProfile, right_col: ColumnProfile) -> float:
    score = 0.0
    if left_col.name == right_col.name:
        score += 0.45
    if _normalized_name(left_col.name) == _normalized_name(right_col.name):
        score += 0.2
    if _column_kind(left_col.dtype) == _column_kind(right_col.dtype):
        score += 0.1
    if left_col.name in left.candidate_primary_keys or right_col.name in right.candidate_primary_keys:
        score += 0.1
    return score


def _distinct_values(
    conn: duckdb.DuckDBPyConnection,
    *,
    table: str,
    column: str,
    limit: int,
    cache: dict[tuple[str, str], set[str]],
) -> set[str]:
    key = (table, column)
    if key in cache:
        return cache[key]
    rows = conn.execute(
        f'SELECT DISTINCT "{column}" FROM {table} WHERE "{column}" IS NOT NULL LIMIT ?',
        [limit],
    ).fetchall()
    values = {str(row[0]) for row in rows}
    cache[key] = values
    return values


def _value_overlap(
    conn: duckdb.DuckDBPyConnection | None,
    *,
    left_table: str,
    left_column: str,
    right_table: str,
    right_column: str,
    sample_limit: int,
    cache: dict[tuple[str, str], set[str]],
) -> dict[str, Any]:
    if conn is None:
        return {
            "sampled": False,
            "exact_overlap": None,
            "normalized_overlap": None,
            "left_distinct_sample": None,
            "right_distinct_sample": None,
        }
    left_values = _distinct_values(conn, table=left_table, column=left_column, limit=sample_limit, cache=cache)
    right_values = _distinct_values(conn, table=right_table, column=right_column, limit=sample_limit, cache=cache)
    if not left_values or not right_values:
        return {
            "sampled": True,
            "exact_overlap": 0.0,
            "normalized_overlap": 0.0,
            "left_distinct_sample": len(left_values),
            "right_distinct_sample": len(right_values),
        }

    denominator = min(len(left_values), len(right_values))
    exact_overlap = len(left_values.intersection(right_values)) / denominator
    left_norm = {_normalize_value(value) for value in left_values if _normalize_value(value)}
    right_norm = {_normalize_value(value) for value in right_values if _normalize_value(value)}
    norm_denominator = min(len(left_norm), len(right_norm)) or 1
    normalized_overlap = len(left_norm.intersection(right_norm)) / norm_denominator
    return {
        "sampled": True,
        "exact_overlap": round(exact_overlap, 4),
        "normalized_overlap": round(normalized_overlap, 4),
        "left_distinct_sample": len(left_values),
        "right_distinct_sample": len(right_values),
    }


def _score_pair(
    left: TableProfile,
    right: TableProfile,
    left_col: ColumnProfile,
    right_col: ColumnProfile,
    overlap: dict[str, Any],
) -> tuple[float, list[str]]:
    reasons: list[str] = []
    score = 0.0

    if left_col.name == right_col.name:
        score += 0.45
        reasons.append("exact_column_name")
    if _normalized_name(left_col.name) == _normalized_name(right_col.name):
        score += 0.2
        reasons.append("normalized_column_name")
    if _column_kind(left_col.dtype) == _column_kind(right_col.dtype):
        score += 0.1
        reasons.append("compatible_dtype")
    if left_col.name in left.candidate_primary_keys or right_col.name in right.candidate_primary_keys:
        score += 0.1
        reasons.append("candidate_primary_key")

    exact = overlap.get("exact_overlap")
    normalized = overlap.get("normalized_overlap")
    if exact is not None and exact > 0:
        score += min(float(exact), 1.0) * 0.3
        reasons.append("exact_value_overlap")
    exact_for_compare = float(exact or 0.0)
    if normalized is not None and float(normalized) > exact_for_compare:
        score += min(float(normalized or 0.0), 1.0) * 0.25
        reasons.append("normalized_value_overlap")

    # Weak name candidates with zero sampled overlap are useful diagnostics but
    # should not outrank candidates whose values actually join.
    if overlap.get("sampled") and exact == 0.0 and normalized == 0.0:
        score = min(score, _base_score(left, right, left_col, right_col))

    return round(min(score, 1.0), 4), reasons


def build_schema_linking_diagnostics(
    profile: DataProfile,
    conn: duckdb.DuckDBPyConnection | None = None,
    *,
    sample_limit: int = 200,
) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    tables = profile.tables
    value_cache: dict[tuple[str, str], set[str]] = {}
    for i, left in enumerate(tables):
        for right in tables[i + 1:]:
            for left_col in left.columns:
                for right_col in right.columns:
                    overlap = _value_overlap(
                        conn,
                        left_table=left.name,
                        left_column=left_col.name,
                        right_table=right.name,
                        right_column=right_col.name,
                        sample_limit=sample_limit,
                        cache=value_cache,
                    )
                    score, reasons = _score_pair(left, right, left_col, right_col, overlap)
                    if score <= 0.0:
                        continue
                    candidates.append(
                        {
                            "left_table": left.name,
                            "left_column": left_col.name,
                            "right_table": right.name,
                            "right_column": right_col.name,
                            "score": score,
                            "reasons": reasons,
                            "left_dtype": left_col.dtype,
                            "right_dtype": right_col.dtype,
                            **overlap,
                        }
                    )
    candidates.sort(
        key=lambda item: (
            item["score"],
            item.get("normalized_overlap") or 0.0,
            item.get("exact_overlap") or 0.0,
        ),
        reverse=True,
    )
    sampled_pairs = [item for item in candidates if item.get("sampled")]
    return {
        "table_count": len(tables),
        "candidate_count": len(candidates),
        "sampled": conn is not None,
        "sample_limit": sample_limit if conn is not None else None,
        "sampled_candidate_count": len(sampled_pairs),
        "top_candidates": candidates[:20],
    }
