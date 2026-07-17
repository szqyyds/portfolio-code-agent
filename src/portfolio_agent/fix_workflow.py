from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
import hashlib
import time

from .approval import ApprovalPolicy, FixApprovalPolicy
from .coding_tools import build_coding_tools, git_diff_snapshot, git_status_snapshot
from .completion import FixCompletionPolicy
from .errors import AgentError, ToolError, WorkflowStopped
from .limits import RunLimits
from .model_client import ModelClient
from .process_runner import RestrictedProcessRunner
from .run_state import FixRunState
from .runner import AgentRunner
from .tools import ExecutionContext, build_default_registry
from .trace import TraceLogger


FIX_SYSTEM_PROMPT = """You are SafePatch Agent, a local code repair agent.
Inspect evidence before proposing changes. Call request_plan_approval with exact relative paths before any write.
Only modify approved paths. Use the configured run_tests tool; you cannot choose or alter its command.
After every successful write, run tests. If tests fail, inspect the failure and repair within the remaining budget.
Do not claim success unless the runtime reports the current revision as verified."""


@dataclass(frozen=True)
class FixConfig:
    test_argv: List[str]
    test_timeout: float = 120.0


@dataclass(frozen=True)
class FixRunReport:
    status: str
    changed: bool
    changed_paths: List[str]
    verified: bool
    dirty_at_start: bool
    test_runs: int
    last_test_exit_code: int
    rounds: int
    tool_calls: int
    repair_rounds: int
    safety_rejections: int
    elapsed_ms: int
    final_text: str
    git_status: str
    git_diff: str


def run_fix(
    task: str,
    model_client: ModelClient,
    workspace: Path,
    write_approval_policy: ApprovalPolicy,
    fix_approval_policy: FixApprovalPolicy,
    trace: TraceLogger,
    allow_write: bool,
    max_rounds: int,
    limits: RunLimits,
    config: FixConfig,
) -> FixRunReport:
    started = time.perf_counter()
    trace_start = len(trace.events)
    runner = RestrictedProcessRunner()
    try:
        initial_status = git_status_snapshot(workspace, runner)
    except ToolError as exc:
        trace.record("run_summary", status="configuration_error", error_type=type(exc).__name__)
        return _empty_report("configuration_error", str(exc), started)
    if initial_status.exit_code != 0:
        trace.record("run_summary", status="configuration_error", git_exit_code=initial_status.exit_code)
        return _empty_report("configuration_error", initial_status.output, started)

    status_lines = [line for line in initial_status.output.splitlines() if line]
    state = FixRunState(dirty_at_start=bool(status_lines))
    initial_fingerprints: Dict[str, Optional[str]] = {}
    prewrite_fingerprints: Dict[str, Optional[str]] = {}
    trace.record("fix_start", dirty_at_start=state.dirty_at_start)
    if status_lines and not fix_approval_policy.approve_dirty_workspace(status_lines):
        return _report_from_state(
            "user_aborted",
            state,
            "dirty workspace rejected by user",
            0,
            trace,
            runner,
            workspace,
            started,
            initial_fingerprints,
            trace_start,
        )
    tools = build_coding_tools(
        state,
        fix_approval_policy,
        runner,
        config.test_argv,
        config.test_timeout,
        trace,
    )

    def guard(path: Path) -> None:
        relative = path.resolve().relative_to(workspace.resolve()).as_posix()
        state.require_write_path(relative)
        current = _file_fingerprint(path)
        if relative not in initial_fingerprints:
            initial_fingerprints[relative] = current
        prewrite_fingerprints[relative] = current

    def observe(path: Path) -> None:
        relative = path.resolve().relative_to(workspace.resolve()).as_posix()
        current = _file_fingerprint(path)
        previous = prewrite_fingerprints.pop(relative, None)
        if current == previous:
            return
        state.record_write(relative)
        trace.record("write_revision_changed", path=relative, revision=state.write_revision)

    context = ExecutionContext(
        workspace_root=workspace,
        allow_write=allow_write,
        approval_policy=write_approval_policy,
        write_guard=guard,
        write_observer=observe,
    )
    agent = AgentRunner(
        model_client=model_client,
        registry=build_default_registry().with_tools(tools),
        workspace_root=workspace,
        approval_policy=write_approval_policy,
        trace=trace,
        allow_write=allow_write,
        max_rounds=max_rounds,
        limits=limits,
        execution_context=context,
        completion_policy=FixCompletionPolicy(state),
        system_prompt=FIX_SYSTEM_PROMPT,
    )
    try:
        result = agent.run(task)
        status = "verified" if state.verified else "unverified"
        final_text = result.final_text
        rounds = result.rounds
    except WorkflowStopped as exc:
        status = exc.status
        final_text = str(exc)
        rounds = _max_round(trace.events[trace_start:])
    except AgentError as exc:
        status = "unverified" if state.changed else "failed"
        if state.test_runs and state.last_test_exit_code != 0:
            status = "failed"
        final_text = str(exc)
        rounds = _max_round(trace.events[trace_start:])
    return _report_from_state(
        status,
        state,
        final_text,
        rounds,
        trace,
        runner,
        workspace,
        started,
        initial_fingerprints,
        trace_start,
    )


def _report_from_state(
    status: str,
    state: FixRunState,
    final_text: str,
    rounds: int,
    trace: TraceLogger,
    runner: RestrictedProcessRunner,
    workspace: Path,
    started: float,
    initial_fingerprints: Dict[str, Optional[str]],
    trace_start: int,
) -> FixRunReport:
    snapshot_errors: List[str] = []
    status_output = ""
    diff_output = ""
    try:
        status_result = git_status_snapshot(workspace, runner)
        status_output = status_result.output
        if status_result.exit_code != 0:
            snapshot_errors.append(status_result.output or "final git status failed")
    except ToolError as exc:
        snapshot_errors.append(str(exc))
    try:
        diff_result = git_diff_snapshot(workspace, runner)
        diff_output = diff_result.output
        if diff_result.exit_code != 0:
            snapshot_errors.append(diff_result.output or "final git diff failed")
    except ToolError as exc:
        snapshot_errors.append(str(exc))

    report_status = "configuration_error" if snapshot_errors else status
    report_verified = False if snapshot_errors else state.verified
    report_text = "; ".join(snapshot_errors) if snapshot_errors else final_text
    events = trace.events[trace_start:]
    tool_calls = sum(1 for event in events if event.get("type") == "tool_call")
    repair_rounds = sum(
        1
        for event in events
        if event.get("type") == "test_end" and event.get("exit_code") not in {0, None}
    )
    final_changed_paths = {
        relative
        for relative, baseline in initial_fingerprints.items()
        if _file_fingerprint(workspace / relative) != baseline
    }
    report = FixRunReport(
        status=report_status,
        changed=bool(final_changed_paths),
        changed_paths=sorted(final_changed_paths),
        verified=report_verified,
        dirty_at_start=state.dirty_at_start,
        test_runs=state.test_runs,
        last_test_exit_code=state.last_test_exit_code,
        rounds=rounds,
        tool_calls=tool_calls,
        repair_rounds=repair_rounds,
        safety_rejections=state.safety_rejections,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        final_text=report_text,
        git_status=status_output,
        git_diff=diff_output,
    )
    trace.record(
        "run_summary",
        status=report.status,
        changed=report.changed,
        verified=report.verified,
        test_runs=report.test_runs,
        tool_calls=report.tool_calls,
        repair_rounds=report.repair_rounds,
        safety_rejections=report.safety_rejections,
    )
    return report


def _empty_report(status: str, message: str, started: float) -> FixRunReport:
    return FixRunReport(
        status=status,
        changed=False,
        changed_paths=[],
        verified=False,
        dirty_at_start=False,
        test_runs=0,
        last_test_exit_code=-1,
        rounds=0,
        tool_calls=0,
        repair_rounds=0,
        safety_rejections=0,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        final_text=message,
        git_status=message,
        git_diff="",
    )


def _max_round(events: List[Dict[str, Any]]) -> int:
    rounds = [int(event.get("round", 0)) for event in events if event.get("type") == "model_response"]
    return max(rounds) if rounds else 0


def _file_fingerprint(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
