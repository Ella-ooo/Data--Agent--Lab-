# Kaggle-Style Examples

`examples/kaggle/` is an offline testbed for competition-style data analysis tasks.
It avoids Kaggle credentials while preserving the useful shape of a competition:
local data files, a natural-language task, evaluator metadata, and a submission
contract.

## Usage

```bash
dal bench list --adapter kaggle --subset demo
dal bench run --adapter kaggle --agent analyze --subset demo
```

## Current Scenario

| Scenario | Purpose | Evaluator |
| --- | --- | --- |
| `customer-churn-risk` | Grouped ranking over a Kaggle-like churn table | Final answer contains `SMB` |
| `customer-churn-risk/tasks/ml_baseline.json` | Regression-style risk submission with validation metrics | Final answer contains `submission` |
| `churn-classification` | Binary classification submission using numeric + categorical features | Final answer contains `submission` |
| `churn-classification/tasks/submission.json` | Probability submission variant for classification | Final answer contains `submission` |

The ML path writes `submission.csv`, `ml_metrics.json`, `feature_importance.csv`,
standard figures, and a Python sandbox log. If `scikit-learn` is available, the
agent uses a tabular pipeline; otherwise it falls back to a deterministic numeric
baseline.

## Extension Path

- Add one folder per competition under `examples/kaggle/{competition}/`.
- Put task metadata in `task.json` and data under `data/`.
- Keep the first evaluator closed-form so it can run in CI.
- Later, add real Kaggle downloads or MLE-bench-style scoring behind the same adapter.
