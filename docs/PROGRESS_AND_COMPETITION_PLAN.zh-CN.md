# Data-Agent-Lab 进度与比赛化路线

日期：2026-07-05

## 1. 当前进度

已完成：

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| 数据接入 | 已实现 | CSV / SQLite / DuckDB，本地只读 DuckDB 执行 |
| Profiling | 已实现 | row count、空值率、distinct、numeric stats、文本字段启发式 |
| Planner | 已增强 | heuristic + 可选 LLM JSON planner；LLM plan 受 DAG tool policy 强制约束 |
| PSE / 验证 | 已实现 | grain、operation completeness、result shape、join loss、claim evidence |
| SQL 执行 | 已实现 | 只读 SQL、result.csv、错误进入 validation |
| 多表 join | 已实现基础版 | join-loss、broken-join block、dirty join deterministic normalization |
| 文本字段抽取 | 已实现基础版 | 年份抽取 golden task |
| 异常检测 | 已增强 | rolling baseline、z-score、percent-change、grouped anomaly diagnostics |
| 回归 | 已实现基础版 | statsmodels OLS、R²、p-value、VIF、样本量与缺失诊断 |
| 编排 | 已实现 | sync pipeline + 可选 LangGraph graph mode |
| 复现 | 已增强 | run artifacts、ledger、checkpoints、resume、notebook、dependency lock、Docker metadata |
| Benchmark | 已增强 | golden / InfiAgent / DataAgentBench / Kaggle-style adapters + dashboard JSON/HTML |
| Kaggle ML baseline | 已增强 | sklearn 候选模型选优，自动分类/回归，生成 `submission.csv`、metrics、feature importance |
| Python/pandas sandbox | 已实现基础版 | 限制 import，记录 stdout/stderr/namespace summary |
| 标准图表 artifacts | 已增强 | matplotlib + Plotly HTML，图表与 textual claim 一致性记录 |
| Plan DAG + tool policy | 已增强 | flat steps 自动转换 DAG，并阻断 LLM 未授权/未知工具节点 |
| Schema linking diagnostics | 已增强 | 列名/类型/PK + exact value overlap + normalized value overlap 候选排序 |
| Blind inspector | 已实现基础版 | 独立检查 plan/code/result/answer/validation 的一致性 |
| Clarification diagnostics | 已实现基础版 | 对模糊问题生成澄清提示和 assumption ledger artifact |
| UI demo | 已增强 | Streamlit 科技感控制台、tabs、validation、artifact 展示 |

当前验证：

- `pytest -q`：全量单测通过。
- `dal bench run --adapter golden --agent analyze --tag core`：Core golden 10/10。
- `dal bench run --adapter kaggle --agent analyze --subset demo`：Kaggle-style demo 4/4。

## 2. 基础功能仍不完善的地方

已补基础版，仍需继续增强：

| 优先级 | 缺口 | 为什么重要 | 建议实现 |
| --- | --- | --- | --- |
| P0 | 外部 benchmark 真跑分仍需补齐 | 论文需要外部数据集实证 | 已有 DAB/InfiAgent adapters 和 dashboard；下一步 clone/整理可用子集并跑完整报告 |
| P0 | Python/pandas 执行 sandbox 仍偏轻量 | Kaggle/ML 任务常需要更复杂特征工程 | 已加 restricted sandbox 与 notebook export；下一步加资源限制、文件白名单 |
| P0 | 图表生成还需要更强表达 | demo 和分析报告需要图表证据 | 已加 Plotly artifact 与一致性记录；下一步加图表选择策略和 UI 图表浏览 |
| P1 | 多表 schema linking 仍需增强 | DAB 强调多数据库、表选择、脏 join key | 已加 value overlap 与 normalized overlap；下一步加 LLM schema linker、跨库采样预算和大表近似匹配 |
| P1 | 交互式澄清仍未进入人机回路 | IDA 类任务需要多轮约束补充 | 已产出 clarification artifact；下一步接 Streamlit/CLI interrupt |
| P1 | Kaggle/MLE 训练还不是高分模型 | 参加比赛需要 metric loop | 已接 sklearn 候选模型选优；下一步接 LightGBM/CatBoost、真实 Kaggle API、leaderboard-style scoring |
| P1 | 统计方法覆盖有限 | 目前只有 OLS 与基础 anomaly | 加 A/B test、cohort、forecast、classification baseline |
| P2 | UI 还不是完整产品 | 目前是 demo console，不是团队协作平台 | 加 run gallery、benchmark dashboard、case cards |

## 3. 最新研究痛点与本项目优化方向

| 研究/Benchmark | 暴露痛点 | 对 Data-Agent-Lab 的优化 |
| --- | --- | --- |
| DataAgentBench | 复杂任务里 FM2 计划错误与 FM4 实现错误占主导；多库、脏 join key、非结构化文本很难 | 保持 PSE + workflow re-execution；已加 blind inspector 与 value-overlap schema linker |
| AIRepr | 可复现性和准确率强相关，单次生成不可靠 | 继续强化 artifact-first；让 evaluator、代码、数据 fingerprint 都参与评分 |
| IDA-Bench / ConDABench | 多轮分析需要澄清、约束追踪、交互式修正 | 已加 clarification diagnostics；下一步接用户确认分支 |
| Data Interpreter | 分层 task/action graph 能显著提升复杂数据任务 | 将 plan 从 flat steps 升级为 DAG，并记录每个 action 的输入/输出 contract |
| MLE-bench | Kaggle-style ML 工程需要训练、验证、submission、metric loop | `examples/kaggle/` 作为离线场；后续接 MLE-bench lite 和 Kaggle API |

参考来源：

- DataAgentBench / DAB: https://arxiv.org/abs/2603.20576
- AIRepr: https://arxiv.org/abs/2502.16395
- IDA-Bench: https://arxiv.org/abs/2505.18223
- MLE-bench: https://arxiv.org/abs/2410.07095
- OpenAI MLE-bench repo: https://github.com/openai/mle-bench

## 4. 参赛化目标

目标不是先追求“万能聊天”，而是做一个可评测、可复现、能和其他模型组合的 data agent baseline。

参赛路线：

1. **Benchmark baseline**
   - golden 继续扩到 20+。
   - Kaggle-style demo 扩到 5 个任务：churn、house price、sales forecasting、fraud, NLP tabular text。
   - DAB SQLite/DuckDB 子集跑通真实 query。

2. **Model comparison harness**
   - 同一 task 可用 heuristic、OpenAI planner、其他模型 planner。
   - 统一输出 pass rate、latency、revision count、validation failures、dashboard HTML。

3. **ML task loop**
   - 训练 sklearn candidate baseline model。
   - 自动生成 validation split。
   - 输出 `submission.csv`、metric.json、feature importance。
   - 后续增加 LightGBM/CatBoost/AutoML 候选、metric-driven retry 与 Kaggle API 提交。

4. **Demo story**
   - Streamlit 首页展示：question -> plan -> SQL/Python -> diagnostics -> benchmark result。
   - 重点讲“它如何知道自己可能错了”。

## 5. 新增 Kaggle 测试场

已新增：

```text
examples/kaggle/
  README.md
  customer-churn-risk/
    task.json
    tasks/ml_baseline.json
    data/train.csv
  churn-classification/
    task.json
    tasks/submission.json
    data/train.csv
```

可运行：

```bash
dal bench list --adapter kaggle --subset demo
dal bench run --adapter kaggle --agent analyze --subset demo
```

该任务验证 agent 是否能回答：

> Which customer segment has the highest average churn risk?

当前答案应为 `SMB`。

同时新增 baseline submission 与二分类任务：

> Train a baseline model to predict churn risk and create a submission file.

该任务会输出：

- `outputs/submission.csv`
- `outputs/ml_metrics.json`
- `outputs/feature_importance.csv`

二分类样例会自动识别 `churned` 为 binary classification，使用数值 + 类别特征训练 sklearn pipeline，并输出 `predicted_churned` 概率列。
