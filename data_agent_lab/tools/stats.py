"""Statistical modeling helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import warnings

import duckdb
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.outliers_influence import variance_inflation_factor


@dataclass
class RegressionResult:
    preview: list[dict]
    output_csv: Path | None
    diagnostics: dict
    error: str | None = None


def _json_float(value) -> float | str | None:
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    if val != val:
        return None
    if val == float("inf"):
        return "inf"
    if val == float("-inf"):
        return "-inf"
    return val


def run_linear_regression(
    conn: duckdb.DuckDBPyConnection,
    *,
    table: str,
    target: str,
    features: list[str],
    output_csv: Path | None = None,
) -> RegressionResult:
    if not target or not features:
        return RegressionResult(preview=[], output_csv=None, diagnostics={}, error="Regression target or features missing")
    cols = [target, *features]
    select_cols = ", ".join(f'"{c}"' for c in cols)
    raw_df = conn.execute(f"SELECT {select_cols} FROM {table}").fetchdf()
    raw_rows = len(raw_df)
    missing_by_column = {col: int(raw_df[col].isna().sum()) for col in cols}
    df = raw_df.dropna()
    dropped_rows = raw_rows - len(df)
    if len(df) <= len(features) + 1:
        diagnostics = {
            "n_raw": raw_rows,
            "n_used": len(df),
            "dropped_rows": dropped_rows,
            "missing_by_column": missing_by_column,
        }
        return RegressionResult(preview=[], output_csv=None, diagnostics=diagnostics, error="Not enough rows for regression")

    y = df[target]
    x = sm.add_constant(df[features], has_constant="add")
    model = sm.OLS(y, x).fit()
    vif_by_feature = _compute_vif(df[features])
    rows = []
    for feature in features:
        rows.append(
            {
                "feature": feature,
                "coef": float(model.params[feature]),
                "pvalue": float(model.pvalues[feature]),
                "abs_coef": abs(float(model.params[feature])),
                "vif": vif_by_feature.get(feature),
            }
        )
    rows.sort(key=lambda r: r["abs_coef"], reverse=True)
    if output_csv:
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(output_csv, index=False)

    diagnostics = {
        "target": target,
        "features": features,
        "n_raw": raw_rows,
        "n_used": len(df),
        "dropped_rows": dropped_rows,
        "missing_by_column": missing_by_column,
        "r_squared": _json_float(model.rsquared),
        "adj_r_squared": _json_float(model.rsquared_adj),
        "f_pvalue": _json_float(model.f_pvalue),
        "condition_number": _json_float(model.condition_number),
        "vif_by_feature": vif_by_feature,
        "max_vif": max((v for v in vif_by_feature.values() if v is not None), default=None),
    }
    return RegressionResult(preview=rows, output_csv=output_csv, diagnostics=diagnostics)


def _compute_vif(features_df: pd.DataFrame) -> dict[str, float | None]:
    if features_df.shape[1] <= 1:
        return {col: None for col in features_df.columns}
    values = features_df.astype(float).to_numpy()
    result: dict[str, float | None] = {}
    for idx, feature in enumerate(features_df.columns):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                result[feature] = _json_float(variance_inflation_factor(values, idx))
        except Exception:  # noqa: BLE001 - VIF is diagnostic-only
            result[feature] = None
    return result
