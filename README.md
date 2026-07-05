# Data-Agent-Lab

**验证原生的可复现数据分析 Agent · Verification-native reproducible data analysis agent**

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

---

## 项目简介 | About

| | |
|---|---|
| **中文名** | **Data-Agent-Lab（数据智能体实验台）** |
| **English** | **Data-Agent-Lab** |
| **功能** | 面向本地 CSV / SQLite / DuckDB 的数据分析 Agent：写 SQL、做验证、留证据、出可复现报告。 |
| **What can we do** | A local data analysis agent that writes SQL, validates every answer, and ships a reproducible evidence package. |

**中文**

Data-Agent-Lab 不是「会聊天的 SQL 工具」，而是一个 **验证原生（verification-native）** 的数据分析工作台。每个答案在输出前都要经过确定性检查（聚合粒度、结果 shape、计划语义等），并自动生成报告、验证日志、pytest evaluator 和完整 audit trail，方便复现与 benchmark 评测。

**English**

Data-Agent-Lab is not a chatbot that happens to run SQL. It is a **verification-native** analysis workbench: every answer passes deterministic checks (aggregation grain, result shape, plan semantics) before release, and each run exports a report, validation log, pytest evaluator, and evidence ledger for reproducibility and benchmarking.

---

## 核心特性 | Features

| 中文 | English |
|------|---------|
| 数据接入与 Profiling（CSV / SQLite / DuckDB） | Ingestion & profiling for CSV, SQLite, DuckDB |
| 计划语义引擎 PSE（拦截错误聚合粒度等） | Plan Semantics Engine (PSE) — blocks bad aggregation grain |
| rolling/z-score/percent-change/grouped 异常检测、回归诊断、文本字段年份抽取 | Rolling/z-score/percent-change/grouped anomaly detection, regression diagnostics, text-field year extraction |
| Join-loss / broken-join / dirty join normalization | Join-loss, broken-join blocking, dirty join normalization |
| 可选 LLM Planner，默认离线启发式回退 | Optional LLM planner with offline heuristic fallback |
| 可选 LangGraph 编排与 validation gate | Optional LangGraph orchestration with validation gate |
| Plan DAG + tool policy、Python/pandas sandbox | Plan DAG + tool policy, Python/pandas sandbox |
| 标准图表 artifact 与 schema linking 诊断 | Standard figure artifacts and schema-linking diagnostics |
| DuckDB 只读 SQL + artifact manifest | Read-only DuckDB SQL + artifact manifest |
| Benchmark 适配器：golden / InfiAgent / DataAgentBench / Kaggle-style | Benchmark adapters: golden, InfiAgent, DAB, Kaggle-style |
| CLI + 科技感 Streamlit 工作台 | CLI + polished Streamlit workbench |

---

## 安装 | Install

```bash
git clone https://github.com/YOUR_USERNAME/Data-Agent-Lab.git
cd Data-Agent-Lab
pip install -e ".[dev]"

# 可选 UI | Optional UI
pip install -e ".[ui]"

# 可选 ML baseline | Optional ML baseline
pip install -e ".[ml]"

# 可选 LangGraph 编排 | Optional LangGraph orchestration
pip install -e ".[graph]"
```

---

## 快速开始 | Quick Start

```bash
# 数据 Profiling | Profile data
dal profile examples/csv_revenue/data

# 运行分析 | Run analysis
dal analyze --question "What was Electronics revenue in 2024-02?" --data examples/csv_revenue/data

# 可选 LLM Planner：默认仍是 heuristic；auto 无配置会回退 | Optional LLM planner
pip install -e ".[llm]"
OPENAI_API_KEY=... dal analyze --planner auto -q "What was Electronics revenue in 2024-02?" --data examples/csv_revenue/data

# 外接 OpenAI-compatible API | External OpenAI-compatible API
export OPENAI_API_KEY="your_external_api_key"
export OPENAI_BASE_URL="https://your-provider.example/v1"
export DAL_LLM_MODEL="your-model-name"
export DAL_LLM_API_MODE="chat"
dal analyze --planner auto -q "What was Electronics revenue in 2024-02?" --data tests/golden/csv_revenue_agg/data

# 更省心：复制 .env.example 为 .env，填入自己的 key；CLI 会自动读取
cp .env.example .env

# OpenRouter ICU 示例：控制台网页是 openrouter.icu / rehdasu.cn，API base 会自动补 /v1
# OPENAI_BASE_URL="https://openrouter.icu/v1"
# DAL_LLM_MODEL="gpt-5.4-mini"
# DAL_LLM_API_MODE="chat"

# 可选 LangGraph 编排，会写入 orchestration/trace.json | Optional graph mode
dal analyze --orchestrator graph -q "What was Electronics revenue in 2024-02?" --data examples/csv_revenue/data

# 检查 / replay 一个历史 run | Inspect / replay a previous run
dal run inspect runs/run_xxx
dal run resume runs/run_xxx

# Golden benchmark（真实 Agent）| Golden benchmark (real agent)
dal bench run --adapter golden --agent analyze --tag core

# Kaggle-style 离线比赛场景 | Offline Kaggle-style scenario
dal bench run --adapter kaggle --agent analyze --subset demo

# Streamlit 工作台 | Streamlit workbench
streamlit run data_agent_lab/ui/streamlit_app.py
```

---

## 项目结构 | Layout

```text
data_agent_lab/
  catalog/          # 接入、profiling、fingerprint | ingestion, profiling
  agents/           # 规划、SQL 生成、流水线 | planner, pipeline
  validation/       # PSE、检查器、evaluator | PSE, validators
  benchmarks/       # golden / infiagent / dab 适配器
  reporting/        # Markdown + HTML 报告
  runtime/          # run 目录与 ledger
  cli/              # dal profile | analyze | bench
  ui/               # Streamlit
tests/golden/       # 回归任务 | regression tasks
docs/               # 设计文档 | design docs
```

---

## 文档 | Documentation

- [PROJECT_DESIGN.md](docs/PROJECT_DESIGN.md) — 项目设计（English）
- [PROJECT_DESIGN.zh-CN.md](docs/PROJECT_DESIGN.zh-CN.md) — 项目设计（中文）
- [EVALUATION_STRATEGY.md](docs/EVALUATION_STRATEGY.md) — 评测与 benchmark 策略
- [PROGRESS_AND_COMPETITION_PLAN.zh-CN.md](docs/PROGRESS_AND_COMPETITION_PLAN.zh-CN.md) — 进度、缺口与比赛化路线

---



## 状态 | Status

Core MVP + S4 analytics + S5 Streamlit workbench 已实现，无需 LLM API 即可跑通 golden benchmark（10/10 pass）、broken-join negative benchmark（1/1 pass）与 Kaggle-style demo（4/4 pass）。LLM Planner 与 LangGraph orchestration 已作为可选能力接入：模型只产出 JSON plan，系统仍会做 profile grounding、PSE、DAG tool-policy enforcement、blind inspection、claim inspection 和 validation gate；graph 模式会导出 orchestration trace。每个节点会写 checkpoint，历史 run 可 inspect / replay-resume，并额外输出 notebook、dependency lock、Docker metadata。异常检测会输出 rolling baseline、z-score、percent-change、grouped anomaly diagnostics；回归任务会输出 R²、p-value、缺失行、样本量和 VIF 共线性诊断；Kaggle-style ML baseline 使用 sklearn candidate pipeline（数值+类别特征，自动分类/回归，validation 选优），输出 `submission.csv`、`ml_metrics.json`、`feature_importance.csv`、Plotly/standard figures 和 Python sandbox log。Benchmark run 会输出 dashboard JSON/HTML。

Stretch remaining：完整 DAB 多库支持、更多统计诊断、human-in-the-loop。

---

## License

MIT — see [LICENSE](LICENSE).
