"""Heuristic planner: question -> machine-readable plan."""

from __future__ import annotations

import re
from typing import Any

from data_agent_lab.catalog.schema import DataProfile, TableProfile
from data_agent_lab.validation.field_extractor import extraction_steps_for_plan


def _pick_table(profile: DataProfile) -> TableProfile:
    return profile.tables[0]


def _find_column(table: TableProfile, keywords: tuple[str, ...]) -> str | None:
    for col in table.columns:
        name = col.name.lower()
        if any(k in name for k in keywords):
            return col.name
    return None


def _find_numeric_column(table: TableProfile, keywords: tuple[str, ...] = ()) -> str | None:
    for col in table.columns:
        if not _is_numeric_dtype(col.dtype):
            continue
        name = col.name.lower()
        if not keywords or any(k in name for k in keywords):
            return col.name
    return None


def _sample_value_mentioned(sample: str, question: str) -> bool:
    sample = sample.strip()
    if not sample:
        return False
    pattern = rf"(?<!\w){re.escape(sample)}(?!\w)"
    return re.search(pattern, question, flags=re.IGNORECASE) is not None


def _parse_filters(question: str, table: TableProfile) -> list[dict[str, Any]]:
    filters: list[dict[str, Any]] = []
    q = question.lower()

    month_col = _find_column(table, ("month", "date", "period"))
    if month_col:
        m = re.search(r"(20\d{2}-\d{2})", question)
        if m:
            filters.append({"column": month_col, "op": "=", "value": m.group(1)})

    for col in table.columns:
        for sample in col.sample_values:
            sv = str(sample)
            if _sample_value_mentioned(sv, question):
                if col.dtype.upper().startswith("VARCHAR") or "CHAR" in col.dtype.upper():
                    filters.append({"column": col.name, "op": "=", "value": sv})
                    break
    return filters


def _parse_year(question: str) -> int | None:
    match = re.search(r"\b((?:19|20)\d{2})\b", question)
    return int(match.group(1)) if match else None


def _find_text_year_column(table: TableProfile) -> str | None:
    for col in table.columns:
        if col.is_unstructured_text:
            return col.name
    return None


def _is_numeric_dtype(dtype: str) -> bool:
    return any(k in dtype.upper() for k in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "BIGINT"))


def _find_id_column(table: TableProfile) -> str | None:
    for col in table.columns:
        name = col.name.lower()
        if name == "id" or name.endswith("_id") or name in {"customer_id", "row_id"}:
            return col.name
    return None


def _find_ml_target_column(question: str, table: TableProfile) -> str | None:
    q = question.lower()
    exact_target_names = {
        "target",
        "label",
        "y",
        "churned",
        "is_churned",
        "converted",
        "defaulted",
    }
    substring_terms = (
        "churn_risk",
        "churn",
        "risk",
        "probability",
        "default",
        "fraud",
        "outcome",
        "class",
        "score",
        "price",
        "sales",
        "demand",
    )
    for col in table.columns:
        name = col.name.lower()
        if name in {"id", "row_id"} or name.endswith("_id"):
            continue
        if name in exact_target_names and (_is_numeric_dtype(col.dtype) or "BOOL" in col.dtype.upper()):
            return col.name
    for col in table.columns:
        name = col.name.lower()
        if name in {"id", "row_id"} or name.endswith("_id"):
            continue
        if any(term in name for term in substring_terms) and (_is_numeric_dtype(col.dtype) or "BOOL" in col.dtype.upper()):
            return col.name
    for col in table.columns:
        name = col.name.lower()
        name_as_words = name.replace("_", " ").replace("-", " ")
        if (name in q or name_as_words in q) and (_is_numeric_dtype(col.dtype) or "BOOL" in col.dtype.upper()):
            return col.name
    return None


def _ml_feature_columns(table: TableProfile, *, target_col: str, id_col: str | None) -> list[str]:
    features: list[str] = []
    for col in table.columns:
        if col.name in {target_col, id_col} or col.is_unstructured_text:
            continue
        if _is_numeric_dtype(col.dtype) or "BOOL" in col.dtype.upper():
            features.append(col.name)
            continue
        if col.unique_count <= max(1, int(table.row_count * 0.8)):
            features.append(col.name)
    return features


def _requested_anomaly_group(
    question: str,
    table: TableProfile,
    *,
    excluded: set[str],
) -> str | None:
    q = question.lower()
    group_terms = (
        "segment",
        "category",
        "product",
        "type",
        "region",
        "country",
        "state",
        "city",
        "market",
        "channel",
        "customer",
        "cohort",
        "department",
        "store",
        "group",
    )
    candidates = [
        col
        for col in table.columns
        if col.name not in excluded
        and not _is_numeric_dtype(col.dtype)
        and not any(k in col.name.lower() for k in ("month", "date", "period", "time"))
    ]
    for col in candidates:
        name = col.name.lower()
        name_as_words = name.replace("_", " ").replace("-", " ")
        if name in q or name_as_words in q:
            return col.name
    for col in candidates:
        name = col.name.lower()
        if any(term in q and term in name for term in group_terms):
            return col.name
    if "grouped" in q and len(candidates) == 1:
        return candidates[0].name
    return None


def _plan_join(question: str, profile: DataProfile) -> dict[str, Any]:
    t1, t2 = profile.tables[0], profile.tables[1]
    keys1 = {c.name for c in t1.columns}
    keys2 = {c.name for c in t2.columns}
    join_keys = list(keys1.intersection(keys2))
    join_key = join_keys[0] if join_keys else t1.columns[0].name
    left_key = next((c for c in t1.columns if c.name == join_key), None)
    right_key = next((c for c in t2.columns if c.name == join_key), None)
    text_join_key = bool(
        left_key
        and right_key
        and ("CHAR" in left_key.dtype.upper() or left_key.dtype.upper().startswith("VARCHAR"))
        and ("CHAR" in right_key.dtype.upper() or right_key.dtype.upper().startswith("VARCHAR"))
    )
    amount_col = _find_column(t2, ("amount", "revenue", "total")) or _find_column(t1, ("amount", "revenue"))
    name_col = _find_column(t1, ("name", "customer"))
    metric = amount_col or "amount"
    return {
        "version": 1,
        "task_type": "descriptive",
        "tables": [t1.name, t2.name],
        "columns": [join_key, metric] + ([name_col] if name_col else []),
        "aggregation_grain": "group",
        "required_operations": ["join", "aggregate"],
        "steps": [
            {"op": "join", "left": t1.name, "right": t2.name, "on": join_key},
            {"op": "aggregate", "group_by": [name_col or join_key], "metric": metric, "agg": "sum"},
        ],
        "join": {
            "left": t1.name,
            "right": t2.name,
            "on": join_key,
            "normalization": "deterministic_text" if text_join_key else None,
        },
        "expected_result_columns": [name_col or join_key, f"total_{metric}"],
        "expect_nonempty": True,
        "uses_limit": False,
    }


def classify_and_plan(question: str, profile: DataProfile) -> dict[str, Any]:
    q = question.lower()

    if len(profile.tables) >= 2 and any(k in q for k in ("join", "total", "per customer", "by customer")):
        return _plan_join(question, profile)

    table = _pick_table(profile)
    table_name = table.name

    if "null" in q and ("column" in q or "rate" in q or "highest" in q):
        cols = [
            {"column": c.name, "null_ratio": c.null_ratio}
            for c in table.columns
        ]
        top = max(cols, key=lambda x: x["null_ratio"]) if cols else None
        return {
            "version": 1,
            "task_type": "data_quality",
            "tables": [table_name],
            "columns": [c.name for c in table.columns],
            "aggregation_grain": "column_level",
            "required_operations": ["profile_nulls", "rank"],
            "steps": [
                {"op": "profile_nulls", "table": table_name},
                {"op": "rank", "by": "null_ratio", "order": "desc"},
            ],
            "expected_result_columns": ["column", "null_ratio"],
            "expect_nonempty": bool(top),
            "answer_template": top["column"] if top else "",
            "quality_target": top,
            "uses_limit": False,
        }

    metric_col = _find_column(table, ("revenue", "amount", "sales", "value", "count"))
    average_metric_col = _find_column(table, ("revenue", "amount", "sales", "value", "rating", "score")) or _find_numeric_column(table)
    category_col = _find_column(table, ("category", "segment", "product", "type"))
    month_col = _find_column(table, ("month", "date", "period"))
    filters = _parse_filters(question, table)
    requested_year = _parse_year(question)
    text_year_col = _find_text_year_column(table)
    risk_col = _find_column(table, ("churn_risk", "risk", "probability", "score"))

    if any(k in q for k in ("train", "model", "predict", "prediction", "submission", "baseline")):
        target_col = _find_ml_target_column(question, table) or risk_col
        if target_col:
            id_col = _find_id_column(table)
            features = _ml_feature_columns(table, target_col=target_col, id_col=id_col)
            return {
                "version": 1,
                "task_type": "ml_baseline",
                "tables": [table_name],
                "columns": [target_col] + ([id_col] if id_col else []) + features,
                "aggregation_grain": "row",
                "required_operations": ["fit_baseline_model", "predict", "write_submission"],
                "steps": [
                    {"op": "fit_baseline_model", "target": target_col, "features": features, "strategy": "sklearn_pipeline_with_numeric_fallback"},
                    {"op": "predict", "target": target_col},
                    {"op": "write_submission", "format": "csv"},
                ],
                "expected_result_columns": ([id_col] if id_col else ["row_id"]) + [f"predicted_{target_col}"],
                "expect_nonempty": True,
                "uses_limit": False,
                "ml": {
                    "target": target_col,
                    "id_column": id_col,
                    "features": features,
                    "metric": "offline_holdout",
                },
            }

    if any(k in q for k in ("abnormal", "anomaly", "anomalous", "unusual")) and metric_col and month_col:
        group_col = _requested_anomaly_group(question, table, excluded={month_col, metric_col})
        group_by = [group_col] if group_col else []
        output_cols = [
            *group_by,
            month_col,
            metric_col,
            "previous_value",
            "abs_change",
            "percent_change",
            "rolling_mean",
            "rolling_stddev",
            "z_score",
            "anomaly_score",
        ]
        return {
            "version": 1,
            "task_type": "anomaly_detection",
            "tables": [table_name],
            "columns": [*group_by, month_col, metric_col],
            "aggregation_grain": "monthly",
            "required_operations": ["window", "rank"],
            "steps": [
                {
                    "op": "window",
                    "partition_by": group_by,
                    "order_by": month_col,
                    "metric": metric_col,
                    "fn": "rolling_baseline",
                    "window": 3,
                },
                {"op": "rank", "by": "anomaly_score", "order": "desc"},
            ],
            "expected_result_columns": output_cols,
            "expect_nonempty": True,
            "uses_limit": False,
            "anomaly": {
                "time_column": month_col,
                "metric": metric_col,
                "group_by": group_by,
                "baseline_window": 3,
                "methods": ["rolling_baseline", "z_score", "percent_change", "lag_change"],
            },
        }

    if any(k in q for k in ("regression", "key driver", "drivers")):
        target_col = _find_column(table, ("sales", "revenue", "amount", "value")) or _find_numeric_column(table)
        features = [c.name for c in table.columns if c.name != target_col and c.numeric_mean is not None]
        return {
            "version": 1,
            "task_type": "regression",
            "tables": [table_name],
            "columns": [target_col] + features if target_col else features,
            "aggregation_grain": "row",
            "required_operations": ["fit_regression", "rank"],
            "steps": [
                {"op": "fit_regression", "target": target_col, "features": features},
                {"op": "rank", "by": "abs_coef", "order": "desc"},
            ],
            "expected_result_columns": ["feature", "coef", "pvalue"],
            "expect_nonempty": True,
            "uses_limit": False,
            "regression": {"target": target_col, "features": features},
        }

    if any(k in q for k in ("highest", "top", "largest", "most")) and any(k in q for k in ("risk", "score")) and risk_col:
        group_col = _requested_anomaly_group(question, table, excluded={risk_col})
        if group_col:
            return {
                "version": 1,
                "task_type": "descriptive",
                "tables": [table_name],
                "columns": [group_col, risk_col],
                "aggregation_grain": "group",
                "required_operations": ["aggregate", "rank"],
                "steps": [
                    {"op": "aggregate", "group_by": [group_col], "metric": risk_col, "agg": "avg", "alias": f"avg_{risk_col}"},
                    {"op": "rank", "by": f"avg_{risk_col}", "order": "desc"},
                ],
                "expected_result_columns": [group_col, f"avg_{risk_col}"],
                "expect_nonempty": True,
                "uses_limit": False,
                "filters": filters,
            }

    if requested_year and text_year_col and metric_col and not filters:
        extracted_name = f"{text_year_col}_year"
        return {
            "version": 1,
            "task_type": "descriptive",
            "tables": [table_name],
            "columns": [text_year_col, metric_col],
            "aggregation_grain": "global",
            "required_operations": ["extract_field", "filter", "aggregate"],
            "steps": [
                {
                    "op": "extract_field",
                    "source_column": text_year_col,
                    "field": "year",
                    "as": extracted_name,
                },
                {"op": "filter", "filters": [{"column": extracted_name, "op": "=", "value": requested_year}]},
                {"op": "aggregate", "metric": metric_col, "agg": "sum"},
            ],
            "expected_result_columns": [f"total_{metric_col}"],
            "expect_nonempty": True,
            "uses_limit": False,
            "filters": [{"column": extracted_name, "op": "=", "value": requested_year}],
            "extraction_columns": [text_year_col],
        }

    if any(k in q for k in ("average", "mean", "avg")) and average_metric_col:
        return {
            "version": 1,
            "task_type": "descriptive",
            "tables": [table_name],
            "columns": [average_metric_col] + [f["column"] for f in filters],
            "aggregation_grain": "global",
            "required_operations": ["aggregate"],
            "steps": [
                {"op": "filter", "filters": filters},
                {"op": "aggregate", "metric": average_metric_col, "agg": "avg", "alias": f"avg_{average_metric_col}"},
            ] if filters else [
                {"op": "aggregate", "metric": average_metric_col, "agg": "avg", "alias": f"avg_{average_metric_col}"},
            ],
            "expected_result_columns": [f"avg_{average_metric_col}"],
            "expect_nonempty": True,
            "uses_limit": False,
            "filters": filters,
            "anti_patterns": ["average_of_group_averages"],
        }

    if "by" in q and metric_col:
        group_cols = []
        if month_col and "month" in q:
            group_cols.append(month_col)
        if category_col and ("category" in q or "product" in q):
            group_cols.append(category_col)
        if not group_cols and category_col:
            group_cols.append(category_col)
        return {
            "version": 1,
            "task_type": "descriptive",
            "tables": [table_name],
            "columns": group_cols + [metric_col],
            "aggregation_grain": "group",
            "required_operations": ["aggregate"],
            "steps": [
                {"op": "aggregate", "group_by": group_cols, "metric": metric_col, "agg": "sum"},
            ],
            "expected_result_columns": group_cols + [f"total_{metric_col}"],
            "expect_nonempty": True,
            "uses_limit": False,
            "filters": filters,
        }

    # Single scalar filter + aggregate
    if metric_col and filters:
        return {
            "version": 1,
            "task_type": "descriptive",
            "tables": [table_name],
            "columns": [metric_col] + [f["column"] for f in filters],
            "aggregation_grain": "global",
            "required_operations": ["filter", "aggregate"],
            "steps": [
                {"op": "filter", "filters": filters},
                {"op": "aggregate", "metric": metric_col, "agg": "sum"},
            ],
            "expected_result_columns": [f"total_{metric_col}"],
            "expect_nonempty": True,
            "uses_limit": False,
            "filters": filters,
        }

    # Fallback: row count
    return {
        "version": 1,
        "task_type": "descriptive",
        "tables": [table_name],
        "columns": [c.name for c in table.columns],
        "aggregation_grain": "global",
        "required_operations": ["aggregate"],
        "steps": [{"op": "aggregate", "metric": "*", "agg": "count"}],
        "expected_result_columns": ["row_count"],
        "expect_nonempty": True,
        "uses_limit": False,
    }


def enrich_plan_with_extractions(plan: dict[str, Any], profile: DataProfile) -> dict[str, Any]:
    table = profile.table(plan["tables"][0])
    if not table:
        return plan
    unstructured = plan.get("extraction_columns") or [c.name for c in table.columns if c.is_unstructured_text]
    if unstructured:
        plan = {**plan, "extraction_columns": unstructured}
        plan["extraction_steps"] = extraction_steps_for_plan(plan, table.columns)
    return plan
