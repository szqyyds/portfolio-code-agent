from pathlib import Path
import sys

import pytest

from portfolio_agent.approval import StaticFixApprovalPolicy, StaticApprovalPolicy
from portfolio_agent.coding_tools import build_coding_tools, git_diff_snapshot, git_status_snapshot
from portfolio_agent.errors import WorkflowStopped
from portfolio_agent.process_runner import ProcessResult, RestrictedProcessRunner
from portfolio_agent.run_state import FixRunState
from portfolio_agent.tools import ExecutionContext, build_default_registry
from portfolio_agent.trace import TraceLogger


def make_fix_registry(tmp_path: Path, state: FixRunState, fix_approval=None, test_argv=None):
    tools = build_coding_tools(
        state=state,
        fix_approval_policy=fix_approval or StaticFixApprovalPolicy(),
        process_runner=RestrictedProcessRunner(),
        test_argv=test_argv or [sys.executable, "-c", "print('tests ok')"],
        test_timeout=2,
        trace=TraceLogger(verbose=False),
    )
    return build_default_registry().with_tools(tools)


class RecordingProcessRunner:
    def __init__(self):
        self.calls = []

    def run(self, argv, cwd, timeout_seconds):
        self.calls.append((argv, cwd, timeout_seconds))
        return ProcessResult(list(argv), 0, 1, False, "snapshot", False)


def test_git_status_snapshot_uses_fixed_process_contract(tmp_path: Path) -> None:
    runner = RecordingProcessRunner()

    result = git_status_snapshot(tmp_path, runner)

    assert runner.calls == [(["git", "status", "--porcelain"], tmp_path, 10)]
    assert result.output == "snapshot"


def test_git_diff_snapshot_uses_fixed_process_contract(tmp_path: Path) -> None:
    runner = RecordingProcessRunner()

    result = git_diff_snapshot(tmp_path, runner)

    assert runner.calls == [(["git", "diff", "--no-ext-diff", "--", "."], tmp_path, 10)]
    assert result.output == "snapshot"


def test_read_file_range_returns_numbered_slice(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    state = FixRunState()
    registry = make_fix_registry(tmp_path, state)
    context = ExecutionContext(tmp_path, False, StaticApprovalPolicy(False))

    result = registry.execute(
        "read_file_range",
        {"path": "app.py", "start_line": 2, "max_lines": 2},
        context,
    )

    assert result["content"] == "2: two\n3: three"


def test_plan_approval_adds_only_safe_relative_paths(tmp_path: Path) -> None:
    state = FixRunState()
    registry = make_fix_registry(tmp_path, state)
    context = ExecutionContext(tmp_path, False, StaticApprovalPolicy(False))

    registry.execute(
        "request_plan_approval",
        {"summary": "fix", "paths": ["src/app.py"], "test_summary": "pytest"},
        context,
    )

    assert state.approved_paths == {"src/app.py"}


def test_rejected_plan_stops_workflow(tmp_path: Path) -> None:
    state = FixRunState()
    registry = make_fix_registry(tmp_path, state, StaticFixApprovalPolicy(plan=False))
    context = ExecutionContext(tmp_path, False, StaticApprovalPolicy(False))

    with pytest.raises(WorkflowStopped) as exc_info:
        registry.execute(
            "request_plan_approval",
            {"summary": "fix", "paths": ["app.py"], "test_summary": "pytest"},
            context,
        )

    assert exc_info.value.status == "plan_rejected"


def test_run_tests_records_current_revision(tmp_path: Path) -> None:
    state = FixRunState()
    state.approve_paths(["app.py"])
    state.record_write("app.py")
    registry = make_fix_registry(tmp_path, state)
    context = ExecutionContext(tmp_path, False, StaticApprovalPolicy(False))

    result = registry.execute("run_tests", {}, context)

    assert result["exit_code"] == 0
    assert result["tested_revision"] == 1
    assert state.verified is True
