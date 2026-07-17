import json
from datetime import datetime
from io import StringIO

from portfolio_agent.trace import TraceLogger


def test_trace_logger_adds_run_metadata_to_events(tmp_path) -> None:
    trace_path = tmp_path / "trace.jsonl"
    logger = TraceLogger(verbose=False, trace_file=trace_path, run_id="run_test")

    logger.record("final", text="done")

    event = logger.events[0]
    assert event["run_id"] == "run_test"
    assert event["elapsed_ms"] >= 0
    datetime.fromisoformat(event["timestamp"])

    persisted = json.loads(trace_path.read_text(encoding="utf-8"))
    assert persisted["run_id"] == "run_test"
    assert persisted["type"] == "final"


def test_trace_logger_redacts_before_memory_and_disk(tmp_path) -> None:
    path = tmp_path / "trace.jsonl"
    logger = TraceLogger(trace_file=path)

    logger.record("tool_call", name="write_file", arguments={"path": "x.txt", "content": "top secret"})

    assert "top secret" not in str(logger.events)
    assert "top secret" not in path.read_text(encoding="utf-8")


def test_trace_logger_redacts_context_before_memory_disk_and_verbose_output(tmp_path) -> None:
    path = tmp_path / "trace.jsonl"
    stream = StringIO()
    logger = TraceLogger(
        verbose=True,
        stream=stream,
        trace_file=path,
        context={"round": "context round secret", "summary": "context summary secret"},
    )

    logger.record("model_response", text="model text secret")

    combined = "{0}\n{1}\n{2}".format(logger.events, path.read_text(encoding="utf-8"), stream.getvalue())
    assert "context round secret" not in str(logger.context)
    assert "context summary secret" not in str(logger.context)
    assert "context round secret" not in combined
    assert "context summary secret" not in combined
    assert "model text secret" not in combined


def test_trace_logger_payload_takes_precedence_over_context_before_redaction(tmp_path) -> None:
    path = tmp_path / "trace.jsonl"
    logger = TraceLogger(trace_file=path, context={"round": 1, "status": "context-status"})

    logger.record("completion_blocked", round=2, status="payload-status")

    assert logger.events[0]["round"] == 2
    assert logger.events[0]["status"] == "payload-status"
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "payload-status"


def test_trace_logger_redact_false_keeps_raw_context_and_payload(tmp_path) -> None:
    path = tmp_path / "trace.jsonl"
    stream = StringIO()
    logger = TraceLogger(
        verbose=True,
        stream=stream,
        trace_file=path,
        context={"round": "raw context round", "summary": "raw context summary"},
        redact=False,
    )

    logger.record("model_response", text="raw payload text")

    assert logger.events[0]["summary"] == "raw context summary"
    assert logger.events[0]["text"] == "raw payload text"
    assert "raw context summary" in path.read_text(encoding="utf-8")
    assert "raw payload text" in path.read_text(encoding="utf-8")
    assert "raw context round" in stream.getvalue()


def test_trace_logger_context_mutation_cannot_reintroduce_raw_text(tmp_path) -> None:
    path = tmp_path / "trace.jsonl"
    logger = TraceLogger(trace_file=path, context={"summary": "original context secret"})
    exposed_context = logger.context
    exposed_context["summary"]["sha256"] = "mutated context secret"

    logger.record("final", text="final secret")

    combined = "{0}\n{1}\n{2}".format(logger.context, logger.events, path.read_text(encoding="utf-8"))
    assert "mutated context secret" not in combined
    assert "original context secret" not in combined


def test_verbose_formatting_handles_bounded_tool_calls_and_output() -> None:
    stream = StringIO()
    logger = TraceLogger(verbose=True, stream=stream)

    logger.record(
        "model_response",
        round=1,
        text="model secret",
        tool_calls=[{"name": "read_file", "arguments": {}} for _ in range(1000)],
    )
    logger.record(
        "tool_call",
        round=1,
        name="run_tests",
        output={"ok": True, "stdout": ["test output secret"] * 1000},
    )

    rendered = stream.getvalue()
    assert len(rendered) < 500
    assert "model secret" not in rendered
    assert "test output secret" not in rendered
    assert "run_tests -> ok" in rendered
