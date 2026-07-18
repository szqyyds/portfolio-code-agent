import json
from dataclasses import replace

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
        dataset_id="p1-smoke",
        task="计算 6 * 7",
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
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["dataset_id"] == "p1-smoke"
    assert payload["task"] == "计算 6 * 7"


def test_trace_writer_redacts_nested_secrets_without_mutating_trace(
    tmp_path, sample_trace
):
    path = tmp_path / "run.jsonl"
    secret_arguments = {
        "request": {
            "apiKey": "plain-api-value-123",
            "auth_token": "plain-token-value-456",
        }
    }
    secret_output = {
        "nested": {
            "client-secret": "plain-client-value-789",
            "password": "plain-password-value-012",
            "message": "Bearer sk-project-secret-345",
            "items": ["safe", "sk-list-secret-678"],
            "lookup": {"sk-map-secret-901": "credential label"},
        },
        "input_tokens": 19,
    }
    secret_trace = replace(
        sample_trace,
        decision=replace(sample_trace.decision, arguments=secret_arguments),
        tool_result=ToolResult(ok=True, output=secret_output),
    )

    JsonlTraceWriter(path).append(secret_trace)

    persisted = path.read_text(encoding="utf-8")
    assert "plain-api-value-123" not in persisted
    assert "plain-token-value-456" not in persisted
    assert "plain-client-value-789" not in persisted
    assert "plain-password-value-012" not in persisted
    assert "sk-project-secret-345" not in persisted
    assert "sk-list-secret-678" not in persisted
    assert "sk-map-secret-901" not in persisted
    assert "[REDACTED]" in persisted
    assert json.loads(persisted)["tool_result"]["output"]["input_tokens"] == 19
    assert secret_trace.decision.arguments == secret_arguments
    assert secret_trace.tool_result.output == secret_output


def test_trace_writer_redacts_free_text_credential_assignments(
    tmp_path, sample_trace
):
    path = tmp_path / "run.jsonl"
    task = "my password is plain-value-123"
    reason = "TOKEN: nested-token-456"
    answer = "api key is answer-value-789"
    final_answer = "authorization: Bearer auth-value-012"
    forms = ["password=pass-eq-111", "api_key=api-eq-222"]
    secret_trace = replace(
        sample_trace,
        task=task,
        decision=replace(sample_trace.decision, reason=reason, answer=answer),
        tool_result=ToolResult(ok=True, output={"forms": forms}),
        final_answer=final_answer,
    )

    JsonlTraceWriter(path).append(secret_trace)

    persisted = path.read_text(encoding="utf-8")
    for secret in (
        "plain-value-123",
        "nested-token-456",
        "answer-value-789",
        "auth-value-012",
        "pass-eq-111",
        "api-eq-222",
    ):
        assert secret not in persisted
    payload = json.loads(persisted)
    assert payload["task"] == "my password is [REDACTED]"
    assert payload["decision"]["reason"] == "TOKEN: [REDACTED]"
    assert payload["decision"]["answer"] == "api key is [REDACTED]"
    assert payload["final_answer"] == "authorization: [REDACTED]"
    assert payload["tool_result"]["output"]["forms"] == [
        "password=[REDACTED]",
        "api_key=[REDACTED]",
    ]
    assert secret_trace.task == task
    assert secret_trace.decision.reason == reason
    assert secret_trace.decision.answer == answer
    assert secret_trace.final_answer == final_answer


def test_trace_writer_redacts_client_secret_text_without_mutating_trace(
    tmp_path, sample_trace
):
    path = tmp_path / "run.jsonl"
    task = "client_secret=plain-secret-value"
    secret_trace = replace(sample_trace, task=task)

    JsonlTraceWriter(path).append(secret_trace)

    persisted = path.read_text(encoding="utf-8")
    assert "plain-secret-value" not in persisted
    assert json.loads(persisted)["task"] == "client_secret=[REDACTED]"
    assert secret_trace.task == task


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
