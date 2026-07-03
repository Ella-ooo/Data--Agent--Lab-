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

## Extension Path

- Add one folder per competition under `examples/kaggle/{competition}/`.
- Put task metadata in `task.json` and data under `data/`.
- Keep the first evaluator closed-form so it can run in CI.
- Later, add real Kaggle downloads or MLE-bench-style scoring behind the same adapter.
