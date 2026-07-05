import json

from data_agent_lab.cli.main import main


def test_analyze_cli_prints_artifact_manifest(tmp_path, capsys):
    code = main(
        [
            "analyze",
            "--question",
            "What was Electronics revenue in 2024-02?",
            "--data",
            "tests/golden/csv_revenue_agg/data",
            "--runs-dir",
            str(tmp_path),
        ]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "Artifact manifest:" in out


def test_run_inspect_and_resume_cli(tmp_path, capsys):
    code = main(
        [
            "analyze",
            "--question",
            "What was Electronics revenue in 2024-02?",
            "--data",
            "tests/golden/csv_revenue_agg/data",
            "--runs-dir",
            str(tmp_path),
        ]
    )
    assert code == 0
    capsys.readouterr()
    run_root = next(tmp_path.glob("run_*"))

    inspect_code = main(["run", "inspect", str(run_root)])
    inspect_out = capsys.readouterr().out
    assert inspect_code == 0
    summary = json.loads(inspect_out)
    assert summary["status"] == "completed"
    assert summary["checkpoint_count"] >= 6
    assert "validation_gate" in summary["trace_nodes"]

    resumed_dir = tmp_path / "resumed"
    resume_code = main(["run", "resume", str(run_root), "--runs-dir", str(resumed_dir)])
    resume_out = capsys.readouterr().out
    assert resume_code == 0
    assert "Resumed from:" in resume_out
    assert any(resumed_dir.glob("run_*"))


def test_bench_manifest_cli_writes_infiagent_manifest(tmp_path):
    csv_path = tmp_path / "data" / "sample.csv"
    csv_path.parent.mkdir(parents=True)
    csv_path.write_text("x\n1\n", encoding="utf-8")
    source = tmp_path / "tasks.jsonl"
    source.write_text(
        json.dumps(
            {
                "id": "cli-demo",
                "question": "What is x?",
                "csv_path": "data/sample.csv",
                "expected": "1",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output = tmp_path / "benchmark_manifest.json"

    code = main(
        [
            "bench",
            "manifest",
            "--adapter",
            "infiagent",
            "--source",
            str(source),
            "--root",
            str(tmp_path),
            "--output",
            str(output),
            "--subset",
            "demo",
        ]
    )

    assert code == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["tasks"][0]["id"] == "cli-demo"
    assert payload["tasks"][0]["csv_path"] == "data/sample.csv"
    assert payload["tasks"][0]["subset"] == "demo"


def test_bench_dashboard_cli_writes_artifacts(tmp_path, capsys):
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            {
                "adapter": "golden",
                "agent": "stub",
                "trials": 1,
                "total_runs": 1,
                "passed_runs": 1,
                "pass_rate": 1.0,
                "task_pass_rates": {"demo/task": 1.0},
                "outcomes": [
                    {
                        "task_id": "demo/task",
                        "trial": 0,
                        "answer": "ok",
                        "passed": True,
                        "reason": "ok",
                        "run_id": "bench_demo",
                        "latency_ms": 12.3,
                        "metadata": {"stage": "golden"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    code = main(["bench", "dashboard", str(report)])
    out = capsys.readouterr().out

    assert code == 0
    assert "dashboard_json" in out
    assert (tmp_path / "dashboard.json").exists()
    assert (tmp_path / "dashboard.html").exists()
