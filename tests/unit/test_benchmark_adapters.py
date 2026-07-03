import json
from pathlib import Path

import pytest

from data_agent_lab.benchmarks.adapters.golden import GoldenBenchmarkAdapter
from data_agent_lab.benchmarks.adapters.infiagent_dabench import InfiAgentDABenchAdapter
from data_agent_lab.benchmarks.adapters.data_agent_bench import DataAgentBenchAdapter
from data_agent_lab.benchmarks.adapters.kaggle import KaggleBenchmarkAdapter
from data_agent_lab.benchmarks.manifest import generate_infiagent_manifest, write_manifest
from data_agent_lab.benchmarks.registry import get_adapter, list_adapters
from data_agent_lab.benchmarks.runner import BenchmarkRunner, build_report
from data_agent_lab.benchmarks.stubs import failing_agent, stub_agent
from data_agent_lab.config import GOLDEN_TASKS_DIR


def test_list_adapters_includes_registered_sources():
    names = {item["name"] for item in list_adapters()}
    assert names == {"golden", "infiagent", "dab", "kaggle"}


def test_golden_adapter_lists_fixtures():
    adapter = GoldenBenchmarkAdapter(root=GOLDEN_TASKS_DIR)
    tasks = adapter.list_tasks()
    ids = {t.task_id for t in tasks}
    assert "csv_revenue_agg/electronics_feb" in ids
    assert "csv_quality/null_rate" in ids
    assert "csv_revenue_agg/overall_average_rating" in ids
    assert "text_field/year_revenue_2020" in ids
    assert "analytics/monthly_revenue_anomaly" in ids
    assert "analytics/grouped_revenue_anomaly" in ids
    assert "stats/regression_key_driver" in ids
    assert "multi_table/dirty_join_normalized" in ids


def test_golden_adapter_tag_filter():
    adapter = GoldenBenchmarkAdapter(root=GOLDEN_TASKS_DIR)
    tasks = adapter.list_tasks(tags={"data-quality"})
    assert len(tasks) == 1
    assert tasks[0].task_id == "csv_quality/null_rate"


def test_runner_with_stub_agent_passes_golden(tmp_path):
    adapter = GoldenBenchmarkAdapter(root=GOLDEN_TASKS_DIR)
    runner = BenchmarkRunner(adapter, output_dir=tmp_path)
    report = runner.run(
        stub_agent,
        agent_name="stub",
        task_ids={"csv_revenue_agg/electronics_feb"},
    )
    assert report.pass_rate == 1.0
    path = runner.persist(report)
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["adapter"] == "golden"


def test_runner_with_failing_agent(tmp_path):
    adapter = GoldenBenchmarkAdapter(root=GOLDEN_TASKS_DIR)
    runner = BenchmarkRunner(adapter, output_dir=tmp_path)
    report = runner.run(
        failing_agent,
        agent_name="failing",
        task_ids={"csv_revenue_agg/electronics_feb"},
    )
    assert report.pass_rate == 0.0


def test_infiagent_adapter_reads_manifest(tmp_path):
    manifest = tmp_path / "benchmark_manifest.json"
    csv_path = tmp_path / "data" / "sample.csv"
    csv_path.parent.mkdir(parents=True)
    csv_path.write_text("x\n1\n", encoding="utf-8")
    manifest.write_text(
        json.dumps(
            {
                "tasks": [
                    {
                        "id": "demo-1",
                        "question": "What is x?",
                        "csv_path": "data/sample.csv",
                        "expected": "1",
                        "eval_type": "exact",
                        "tags": ["demo"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    adapter = InfiAgentDABenchAdapter(root=tmp_path, manifest=manifest)
    tasks = adapter.list_tasks()
    assert len(tasks) == 1
    passed, _ = adapter.evaluate(tasks[0], "1")
    assert passed is True


def test_kaggle_adapter_lists_offline_examples():
    adapter = KaggleBenchmarkAdapter()
    tasks = adapter.list_tasks(subset="demo")
    ids = {task.task_id for task in tasks}
    assert "kaggle/customer_churn_highest_risk_segment" in ids
    assert "kaggle/customer_churn_baseline_submission" in ids
    assert "kaggle/churn_classification_submission" in ids
    assert "kaggle/churn_classification_probability_submission" in ids
    task = [t for t in tasks if t.task_id == "kaggle/customer_churn_highest_risk_segment"][0]
    assert task.metadata["competition"] == "customer-churn-risk"
    assert adapter.evaluate(task, "SMB has the highest average churn risk") == (
        True,
        "contains expected substring",
    )


def test_generate_infiagent_manifest_from_task_json(tmp_path):
    csv_path = tmp_path / "data" / "sample.csv"
    csv_path.parent.mkdir(parents=True)
    csv_path.write_text("x\n1\n", encoding="utf-8")
    source = tmp_path / "tasks.json"
    source.write_text(
        json.dumps(
            {
                "tasks": [
                    {
                        "task_id": "demo-json",
                        "prompt": "What is x?",
                        "data_path": "data/sample.csv",
                        "answer": "1",
                        "type": "exact",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = generate_infiagent_manifest(
        source=source,
        root=tmp_path,
        default_tags=["infiagent", "demo"],
        default_subset="demo",
    )
    output = write_manifest(manifest, tmp_path / "benchmark_manifest.json")

    adapter = InfiAgentDABenchAdapter(root=tmp_path, manifest=output)
    tasks = adapter.list_tasks(subset="demo")
    assert len(tasks) == 1
    assert tasks[0].task_id == "demo-json"
    assert tasks[0].data_paths == (str(csv_path.resolve()),)


def test_dab_adapter_requires_root():
    adapter = get_adapter("dab")
    with pytest.raises(ValueError, match="requires --root"):
        adapter.list_tasks()


def test_dab_adapter_lists_sqlite_duckdb_subset_fixture(tmp_path):
    dataset = tmp_path / "query_deps_dev_v1"
    query_dir = dataset / "query1"
    data_dir = dataset / "query_dataset"
    query_dir.mkdir(parents=True)
    data_dir.mkdir()
    (dataset / "db_description.txt").write_text("demo db", encoding="utf-8")
    (data_dir / "demo.db").write_text("", encoding="utf-8")
    (query_dir / "query.json").write_text(json.dumps("What is demo?"), encoding="utf-8")
    (query_dir / "validate.py").write_text("def validate(answer):\n    return answer == 'ok', 'checked'\n", encoding="utf-8")

    adapter = DataAgentBenchAdapter(root=tmp_path, datasets=frozenset({"deps_dev_v1"}))
    tasks = adapter.list_tasks(subset="deps_dev_v1")

    assert len(tasks) == 1
    assert tasks[0].task_id == "deps_dev_v1/q1"
    assert tasks[0].question == "What is demo?"
    assert tasks[0].metadata["dataset"] == "deps_dev_v1"
    assert adapter.evaluate(tasks[0], "ok") == (True, "checked")


def test_build_report_aggregates_trials():
    from data_agent_lab.benchmarks.base import TaskRunOutcome

    outcomes = [
        TaskRunOutcome("t1", 0, "a", True, "ok"),
        TaskRunOutcome("t1", 1, "b", False, "no"),
    ]
    report = build_report(adapter="golden", agent="x", trials=2, outcomes=outcomes)
    assert report.pass_rate == 0.5
    assert report.task_pass_rates["t1"] == 0.5
