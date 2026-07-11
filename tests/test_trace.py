import json
from datetime import datetime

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
