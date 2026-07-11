from pathlib import Path

import pytest

from portfolio_agent.approval import StaticApprovalPolicy
from portfolio_agent.errors import AgentError
from portfolio_agent.model_client import MockModelClient, ModelResult, ToolCall
from portfolio_agent.runner import AgentRunner
from portfolio_agent.tools import build_default_registry
from portfolio_agent.trace import TraceLogger


def test_runner_executes_tool_loop_and_returns_final_answer(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("Portfolio agent notes\n", encoding="utf-8")
    model = MockModelClient(
        script=[
            ModelResult(
                response_id="resp_1",
                tool_calls=[ToolCall(call_id="call_1", name="read_file", arguments={"path": "README.md"})],
            ),
            ModelResult(response_id="resp_2", text="The README says: Portfolio agent notes"),
        ]
    )
    trace = TraceLogger(verbose=False)
    runner = AgentRunner(
        model_client=model,
        registry=build_default_registry(),
        workspace_root=tmp_path,
        approval_policy=StaticApprovalPolicy(approve=True),
        trace=trace,
    )

    result = runner.run("Read the README")

    assert result.final_text == "The README says: Portfolio agent notes"
    assert [event["type"] for event in trace.events] == ["model_response", "tool_call", "model_response", "final"]
    tool_event = next(event for event in trace.events if event["type"] == "tool_call")
    assert tool_event["duration_ms"] >= 0
    assert model.requests[1].previous_response_id == "resp_1"
    assert model.requests[1].input_items[0]["type"] == "function_call_output"
    assert '"Portfolio agent notes' in model.requests[1].input_items[0]["output"]


def test_runner_raises_when_max_rounds_is_reached(tmp_path: Path) -> None:
    model = MockModelClient(
        script=[
            ModelResult(
                response_id="resp_1",
                tool_calls=[ToolCall(call_id="call_1", name="calculator", arguments={"expression": "1+1"})],
            )
        ]
    )
    runner = AgentRunner(
        model_client=model,
        registry=build_default_registry(),
        workspace_root=tmp_path,
        approval_policy=StaticApprovalPolicy(approve=True),
        max_rounds=1,
    )

    with pytest.raises(AgentError, match="maximum round"):
        runner.run("Keep using tools")
