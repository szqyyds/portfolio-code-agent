from pathlib import Path

import pytest

from portfolio_agent.approval import StaticApprovalPolicy
from portfolio_agent.errors import AgentError
from portfolio_agent.limits import RunLimits, RunUsage
from portfolio_agent.model_client import MockModelClient, ModelResult, ToolCall
from portfolio_agent.runner import AgentRunner
from portfolio_agent.tools import build_default_registry


def make_runner(tmp_path: Path, limits: RunLimits) -> AgentRunner:
    (tmp_path / "README.md").write_text("Portfolio agent notes\n", encoding="utf-8")
    model = MockModelClient(
        script=[
            ModelResult(
                response_id="resp_1",
                tool_calls=[ToolCall(call_id="call_1", name="read_file", arguments={"path": "README.md"})],
            ),
            ModelResult(response_id="resp_2", text="done"),
        ]
    )
    return AgentRunner(
        model_client=model,
        registry=build_default_registry(),
        workspace_root=tmp_path,
        approval_policy=StaticApprovalPolicy(approve=True),
        limits=limits,
    )


def test_run_limits_rejects_too_many_tool_calls(tmp_path: Path) -> None:
    runner = make_runner(tmp_path, RunLimits(max_tool_calls=0))

    with pytest.raises(AgentError, match="tool call limit"):
        runner.run("read README.md")


def test_run_limits_rejects_total_tool_output_chars(tmp_path: Path) -> None:
    runner = make_runner(tmp_path, RunLimits(max_total_tool_output_chars=10))

    with pytest.raises(AgentError, match="tool output limit"):
        runner.run("read README.md")


def test_run_usage_estimates_tokens_from_characters() -> None:
    usage = RunUsage()

    usage.add_tool_output("abcd" * 10)

    assert usage.total_tool_output_chars == 40
    assert usage.estimated_tokens == 10
