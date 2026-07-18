import csv
import json
from pathlib import Path

import pytest

from nuc_router.benchmark import (
    BenchmarkConfig,
    compare_reports,
    run_benchmark,
)
from nuc_router.policies import PromptGatePolicy
from nuc_router.providers import MockModelClient
from nuc_router.schemas import Action, Decision
from nuc_router.trace import load_traces


class ExactPolicy:
    name = "exact-policy"
    provider = "stub-provider"
    model = "stub-model"

    def decide(self, task, tools):
        del tools
        if "6 * 7" in task:
            return Decision(
                action=Action.TOOL_CALL,
                tool_name="calculator",
                arguments={"expression": "6 * 7"},
                exposed_tools=("calculator",),
                provider=self.provider,
                model=self.model,
            )
        return Decision(
            action=Action.DIRECT_ANSWER,
            answer="hello",
            provider=self.provider,
            model=self.model,
        )


def write_dataset(path):
    rows = [
        {
            "id": "direct",
            "query": "Say hello.",
            "gold_action": "direct_answer",
        },
        {
            "id": "tool",
            "query": "Calculate 6 * 7.",
            "gold_action": "tool_call",
            "gold_tool": "calculator",
            "gold_arguments": {"expression": "6 * 7"},
        },
    ]
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def test_run_benchmark_writes_stable_trace_and_report_artifacts(tmp_path):
    dataset_path = tmp_path / "smoke.jsonl"
    run_dir = tmp_path / "runs"
    write_dataset(dataset_path)
    config = BenchmarkConfig(
        dataset_path=dataset_path,
        policy=ExactPolicy(),
        provider="stub-provider",
        model="stub-model",
        seed=17,
        run_dir=run_dir,
    )

    report = run_benchmark(config)

    assert report.metrics.sample_count == 2
    assert report.metrics.task_success_rate == 1.0
    assert report.trace_path == run_dir / (report.run_id + ".traces.jsonl")
    assert report.report_path == run_dir / (report.run_id + ".report.json")
    traces = load_traces(report.trace_path)
    assert len(traces) == 2
    assert {trace.provider for trace in traces} == {"stub-provider"}
    assert {trace.model for trace in traces} == {"stub-model"}
    payload = json.loads(report.report_path.read_text(encoding="utf-8"))
    assert list(payload) == [
        "report_version",
        "run_id",
        "dataset_id",
        "dataset_path",
        "policy",
        "provider",
        "model",
        "seed",
        "limit",
        "trace_path",
        "metrics",
    ]
    assert payload["metrics"]["task_success_rate"] == 1.0


def test_rerunning_same_config_replaces_trace_instead_of_appending(tmp_path):
    dataset_path = tmp_path / "smoke.jsonl"
    write_dataset(dataset_path)
    config = BenchmarkConfig(
        dataset_path=dataset_path,
        policy=ExactPolicy(),
        provider="stub-provider",
        model="stub-model",
        seed=17,
        run_dir=tmp_path / "runs",
    )

    first = run_benchmark(config)
    first_order = [trace.task_id for trace in load_traces(first.trace_path)]
    second = run_benchmark(config)
    second_order = [trace.task_id for trace in load_traces(second.trace_path)]

    assert first.run_id == second.run_id
    assert first_order == second_order
    assert len(second_order) == 2


def test_run_benchmark_uses_prompt_gate_decision_metadata_end_to_end(tmp_path):
    dataset_path = tmp_path / "direct.jsonl"
    dataset_path.write_text(
        json.dumps(
            {
                "id": "direct",
                "query": "Say hello.",
                "gold_action": "direct_answer",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    config = BenchmarkConfig(
        dataset_path=dataset_path,
        policy=PromptGatePolicy(MockModelClient()),
        provider="mock",
        model="mock-router-v1",
        seed=0,
        run_dir=tmp_path / "runs",
    )

    report = run_benchmark(config)

    trace = load_traces(report.trace_path)[0]
    assert report.metrics.task_success_rate == 1.0
    assert (trace.provider, trace.model) == ("mock", "mock-router-v1")
    assert (trace.decision.provider, trace.decision.model) == (
        "mock",
        "mock-router-v1",
    )


def test_run_benchmark_executes_supported_chinese_weather_cities(tmp_path):
    dataset_path = tmp_path / "weather.jsonl"
    rows = [
        {
            "id": "weather-" + city,
            "query": city + "天气如何",
            "gold_action": "tool_call",
            "gold_tool": "weather_lookup",
            "gold_arguments": {"city": city},
        }
        for city in ("北京", "上海", "深圳")
    ]
    dataset_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    config = BenchmarkConfig(
        dataset_path=dataset_path,
        policy=PromptGatePolicy(MockModelClient()),
        provider="mock",
        model="mock-router-v1",
        seed=0,
        run_dir=tmp_path / "runs",
    )

    report = run_benchmark(config)

    traces = load_traces(report.trace_path)
    assert report.metrics.task_success_rate == 1.0
    assert all(trace.success for trace in traces)
    assert {trace.tool_result.output["city"] for trace in traces} == {
        "Beijing",
        "Shanghai",
        "Shenzhen",
    }


def test_run_benchmark_rejects_config_policy_metadata_mismatch(tmp_path):
    dataset_path = tmp_path / "smoke.jsonl"
    write_dataset(dataset_path)
    config = BenchmarkConfig(
        dataset_path=dataset_path,
        policy=ExactPolicy(),
        provider="different-provider",
        model="stub-model",
        seed=17,
        run_dir=tmp_path / "runs",
    )

    with pytest.raises(ValueError, match="provider must match policy metadata"):
        run_benchmark(config)


def report_payload(policy):
    return {
        "report_version": "1.0",
        "run_id": policy,
        "dataset_id": "p1-smoke",
        "dataset_path": "datasets/p1/smoke.jsonl",
        "policy": policy,
        "provider": "mock",
        "model": "mock-router-v1",
        "seed": 0,
        "limit": None,
        "trace_path": policy + ".traces.jsonl",
        "metrics": {
            "sample_count": 40,
            "action_accuracy": 0.5,
            "macro_f1": 0.4,
            "unnecessary_call_rate": 0.2,
            "missed_call_rate": 0.3,
            "tool_hallucination_rate": 0.0,
            "tool_selection_accuracy": 0.6,
            "task_success_rate": 0.45,
            "avg_schema_tokens": 32.0,
            "avg_input_tokens": 10.0,
            "avg_output_tokens": 2.0,
            "avg_decision_latency_ms": 1.0,
            "avg_tool_latency_ms": 0.5,
            "avg_total_latency_ms": 1.5,
        },
    }


def test_compare_orders_policies_and_writes_stable_csv_markdown(tmp_path):
    report_b_path = tmp_path / "b.report.json"
    report_a_path = tmp_path / "a.report.json"
    report_b_path.write_text(
        json.dumps(report_payload("never-call")), encoding="utf-8"
    )
    report_a_path.write_text(
        json.dumps(report_payload("always-call")), encoding="utf-8"
    )

    comparison = compare_reports(
        [report_b_path, report_a_path], tmp_path / "reports" / "comparison"
    )

    assert [row.policy for row in comparison.rows] == [
        "always-call",
        "never-call",
    ]
    assert comparison.csv_path.is_file()
    assert comparison.markdown_path.is_file()
    with comparison.csv_path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["policy"] for row in rows] == ["always-call", "never-call"]
    assert list(rows[0]) == list(comparison.columns)
    markdown = comparison.markdown_path.read_text(encoding="utf-8")
    assert markdown.startswith("| dataset_id | policy | provider | model | seed |")
    assert "| always-call |" in markdown
