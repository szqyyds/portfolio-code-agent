from pathlib import Path

import pytest

from portfolio_agent.approval import StaticApprovalPolicy
from portfolio_agent.completion import CompletionDecision
from portfolio_agent.errors import AgentError
from portfolio_agent.model_client import MockModelClient, ModelResult, ToolCall
from portfolio_agent.runner import AgentRunner
from portfolio_agent.tools import ExecutionContext, Tool, ToolRegistry, build_default_registry
from portfolio_agent.trace import TraceLogger


class BlockOncePolicy:
    def __init__(self) -> None:
        self.calls = 0

    def evaluate(self, final_text: str) -> CompletionDecision:
        self.calls += 1
        if self.calls == 1:
            return CompletionDecision(False, "run tests first", "verification_required")
        return CompletionDecision(True)


class AlwaysRejectPolicy:
    def evaluate(self, final_text: str) -> CompletionDecision:
        return CompletionDecision(False, "keep working", "completion_blocked")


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


def test_runner_bounds_rejected_completions_by_max_rounds(tmp_path: Path) -> None:
    model = MockModelClient(
        script=[
            ModelResult(response_id="resp_1", text="premature one"),
            ModelResult(response_id="resp_2", text="premature two"),
        ]
    )
    runner = AgentRunner(
        model_client=model,
        registry=build_default_registry(),
        workspace_root=tmp_path,
        completion_policy=AlwaysRejectPolicy(),
        max_rounds=2,
    )

    with pytest.raises(AgentError, match="maximum round"):
        runner.run("fix it")

    assert len(model.requests) == 2


def test_runner_returns_policy_feedback_to_model_before_finishing(tmp_path: Path) -> None:
    model = MockModelClient(
        script=[
            ModelResult(response_id="resp_1", text="premature"),
            ModelResult(response_id="resp_2", text="verified"),
        ]
    )
    runner = AgentRunner(
        model_client=model,
        registry=build_default_registry(),
        workspace_root=tmp_path,
        completion_policy=BlockOncePolicy(),
    )

    result = runner.run("fix it")

    assert result.final_text == "verified"
    assert result.rounds == 2
    assert model.requests[1].input_items == [
        {"type": "policy_feedback", "content": "run tests first"}
    ]
    assert any(
        event["type"] == "verification_required" and event.get("round") == 1
        for event in result.trace_events
    )
    assert not any(
        event["type"] == "final" and event.get("text") == "premature"
        for event in result.trace_events
    )


def test_runner_reuses_caller_owned_execution_context(tmp_path: Path) -> None:
    seen_contexts = []
    seen_allow_write = []

    def observe_context(_arguments, context: ExecutionContext):
        seen_contexts.append(context)
        seen_allow_write.append(context.allow_write)
        context.allow_write = False
        return {"observed": True}

    execution_context = ExecutionContext(
        workspace_root=tmp_path,
        allow_write=True,
        approval_policy=StaticApprovalPolicy(approve=True),
    )
    registry = ToolRegistry(
        [
            Tool(
                name="observe_context",
                description="Record the execution context.",
                parameters={"type": "object", "properties": {}},
                handler=observe_context,
            )
        ]
    )
    model = MockModelClient(
        script=[
            ModelResult(
                response_id="resp_1",
                tool_calls=[
                    ToolCall(
                        call_id="call_1",
                        name="observe_context",
                        arguments={},
                    ),
                    ToolCall(
                        call_id="call_2",
                        name="observe_context",
                        arguments={},
                    ),
                ],
            ),
            ModelResult(response_id="resp_2", text="observed"),
        ]
    )
    runner = AgentRunner(
        model_client=model,
        registry=registry,
        workspace_root=tmp_path,
        execution_context=execution_context,
    )

    runner.run("observe the context twice")

    assert len(seen_contexts) == 2
    assert all(context is execution_context for context in seen_contexts)
    assert seen_allow_write == [True, False]


def test_runner_uses_custom_system_prompt_with_runtime_context(tmp_path: Path) -> None:
    model = MockModelClient(script=[ModelResult(response_id="resp_1", text="done")])
    runner = AgentRunner(
        model_client=model,
        registry=build_default_registry(),
        workspace_root=tmp_path,
        system_prompt="custom system",
        runtime_context="provider: test",
    )

    runner.run("task")

    assert model.requests[0].input_items[0] == {
        "role": "system",
        "content": "custom system\n\nRuntime context:\nprovider: test",
    }
