"""Statistical validation checks."""

from __future__ import annotations

from typing import Any

from data_agent_lab.validation.types import Severity, ValidationCheck


def _numeric_vif(value: object) -> float | None:
    if value == "inf":
        return float("inf")
    if value == "-inf":
        return float("-inf")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def validate_regression_diagnostics(
    diagnostics: dict[str, Any],
    rows: list[dict],
    *,
    min_rows_per_parameter: int = 5,
    high_vif_threshold: float = 10.0,
) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    n_used = int(diagnostics.get("n_used") or 0)
    features = diagnostics.get("features") or []
    parameter_count = len(features) + 1
    min_required = parameter_count * min_rows_per_parameter

    sample_ok = n_used >= min_required
    checks.append(
        ValidationCheck(
            "regression_sample_size",
            Severity.WARNING if not sample_ok else Severity.INFO,
            sample_ok,
            f"Regression used {n_used} rows for {parameter_count} parameters",
            {"n_used": n_used, "parameter_count": parameter_count, "recommended_min_rows": min_required},
        )
    )

    dropped_rows = int(diagnostics.get("dropped_rows") or 0)
    n_raw = int(diagnostics.get("n_raw") or 0)
    drop_ratio = dropped_rows / n_raw if n_raw else 0.0
    missing_ok = drop_ratio <= 0.2
    checks.append(
        ValidationCheck(
            "regression_missingness",
            Severity.WARNING if not missing_ok else Severity.INFO,
            missing_ok,
            f"Dropped {dropped_rows}/{n_raw} rows before regression",
            {
                "dropped_rows": dropped_rows,
                "n_raw": n_raw,
                "drop_ratio": round(drop_ratio, 6),
                "missing_by_column": diagnostics.get("missing_by_column", {}),
            },
        )
    )

    r_squared = diagnostics.get("r_squared")
    checks.append(
        ValidationCheck(
            "regression_fit_summary",
            Severity.INFO,
            True,
            f"R-squared={r_squared}",
            {
                "r_squared": r_squared,
                "adj_r_squared": diagnostics.get("adj_r_squared"),
                "f_pvalue": diagnostics.get("f_pvalue"),
                "condition_number": diagnostics.get("condition_number"),
            },
        )
    )

    significant = [row for row in rows if row.get("pvalue") is not None and float(row["pvalue"]) <= 0.05]
    checks.append(
        ValidationCheck(
            "regression_significant_features",
            Severity.WARNING if not significant else Severity.INFO,
            bool(significant),
            "At least one feature has p<=0.05" if significant else "No feature has p<=0.05",
            {"significant_features": [row.get("feature") for row in significant]},
        )
    )

    high_vif = {}
    for feature, vif in (diagnostics.get("vif_by_feature") or {}).items():
        numeric_vif = _numeric_vif(vif)
        if numeric_vif is not None and numeric_vif >= high_vif_threshold:
            high_vif[feature] = vif
    checks.append(
        ValidationCheck(
            "regression_multicollinearity",
            Severity.WARNING if high_vif else Severity.INFO,
            not high_vif,
            "High VIF suggests multicollinearity" if high_vif else "No high VIF detected",
            {"high_vif": high_vif, "threshold": high_vif_threshold},
        )
    )
    return checks
