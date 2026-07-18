import json

import pytest

from nuc_router.schemas import Action, Decision, RunTrace, ToolResult
from nuc_router.trace import JsonlTraceWriter, load_traces


@pytest.fixture
def sample_trace():
    decision = Decision(
        action=Action.TOOL_CALL,
        reason="需要计算",
        tool_name="calculator",
        arguments={"expression": "6 * 7"},
        exposed_tools=("calculator",),
        provider="mock",
        model="deterministic",
        input_tokens=12,
        output_tokens=4,
    )
    return RunTrace(
        task_id="案例-1",
        decision=decision,
        tool_result=ToolResult(ok=True, output={"value": 42}),
        final_answer="工具计算结果为 42",
        success=True,
        provider="mock",
        model="deterministic",
        input_tokens=12,
        output_tokens=4,
        schema_tokens=32,
        decision_latency_ms=2,
        tool_latency_ms=1,
        total_latency_ms=3,
    )


def test_jsonl_trace_round_trip(tmp_path, sample_trace):
    path = tmp_path / "run.jsonl"

    JsonlTraceWriter(path).append(sample_trace)

    assert load_traces(path) == [sample_trace]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1


def test_trace_file_does_not_contain_api_key(tmp_path, sample_trace):
    path = tmp_path / "run.jsonl"

    JsonlTraceWriter(path).append(sample_trace)

    assert "DEEPSEEK_API_KEY" not in path.read_text(encoding="utf-8")


def test_writer_appends_one_versioned_object_per_line(tmp_path, sample_trace):
    path = tmp_path / "run.jsonl"
    writer = JsonlTraceWriter(path)

    writer.append(sample_trace)
    writer.append(sample_trace)

    payloads = [json.loads(line) for line in path.read_text().splitlines()]
    assert [payload["trace_version"] for payload in payloads] == ["1.0", "1.0"]
    assert load_traces(path) == [sample_trace, sample_trace]


def test_loader_rejects_unsupported_trace_version(tmp_path):
    path = tmp_path / "run.jsonl"
    path.write_text('{"trace_version":"2.0"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="unsupported trace version"):
        load_traces(path)
