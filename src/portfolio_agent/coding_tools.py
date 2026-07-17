from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .approval import FixApprovalPolicy, PlanRequest, TestRequest
from .errors import ToolError, WorkflowStopped
from .process_runner import ProcessResult, RestrictedProcessRunner
from .run_state import FixRunState
from .tools import MAX_READ_BYTES, ExecutionContext, Tool, _display_path, _read_text, _safe_path
from .trace import TraceLogger


def git_status_snapshot(workspace: Path, runner: RestrictedProcessRunner) -> ProcessResult:
    return runner.run(["git", "status", "--porcelain"], workspace, 10)


def git_diff_snapshot(workspace: Path, runner: RestrictedProcessRunner) -> ProcessResult:
    return runner.run(["git", "diff", "--no-ext-diff", "--", "."], workspace, 10)


def build_coding_tools(
    state: FixRunState,
    fix_approval_policy: FixApprovalPolicy,
    process_runner: RestrictedProcessRunner,
    test_argv: List[str],
    test_timeout: float,
    trace: TraceLogger,
) -> List[Tool]:
    def read_file_range(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        path = _safe_path(context.workspace_root, _require_text(arguments, "path"))
        start_line = arguments.get("start_line", 1)
        max_lines = arguments.get("max_lines", 200)
        if not isinstance(start_line, int) or start_line < 1:
            raise ToolError("start_line must be a positive integer")
        if not isinstance(max_lines, int) or max_lines < 1 or max_lines > 500:
            raise ToolError("max_lines must be between 1 and 500")
        if not path.is_file():
            raise ToolError("File does not exist: {0}".format(_display_path(context.workspace_root, path)))
        if path.stat().st_size > MAX_READ_BYTES:
            raise ToolError("File is too large to read")
        lines = _read_text(path).splitlines()
        selected = lines[start_line - 1 : start_line - 1 + max_lines]
        content = "\n".join(
            "{0}: {1}".format(number, line)
            for number, line in enumerate(selected, start=start_line)
        )
        return {"path": _display_path(context.workspace_root, path), "content": content}

    def git_status(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        result = git_status_snapshot(context.workspace_root, process_runner)
        return _process_payload(result)

    def git_diff(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        result = git_diff_snapshot(context.workspace_root, process_runner)
        return _process_payload(result)

    def request_plan_approval(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        summary = _require_text(arguments, "summary")
        test_summary = _require_text(arguments, "test_summary")
        raw_paths = arguments.get("paths")
        if not isinstance(raw_paths, list) or not raw_paths or not all(isinstance(item, str) for item in raw_paths):
            raise ToolError("paths must be a non-empty list of strings")
        paths = [_display_path(context.workspace_root, _safe_path(context.workspace_root, item)) for item in raw_paths]
        trace.record("plan_requested", paths=paths, summary=summary)
        if not fix_approval_policy.approve_plan(PlanRequest(summary, paths, test_summary)):
            state.reject_plan()
            trace.record("plan_rejected", paths=paths)
            raise WorkflowStopped("plan_rejected", "plan rejected by user")
        state.approve_paths(paths)
        trace.record("plan_approved", paths=paths)
        return {"approved": True, "paths": paths}

    def run_tests(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        request = TestRequest(list(test_argv), context.workspace_root)
        if not fix_approval_policy.approve_test(request):
            raise WorkflowStopped("user_aborted", "test execution rejected by user")
        trace.record("test_start", argv=list(test_argv), revision=state.write_revision)
        result = process_runner.run(test_argv, context.workspace_root, test_timeout)
        exit_code = -1 if result.exit_code is None else result.exit_code
        state.record_test(exit_code)
        trace.record(
            "test_end",
            exit_code=result.exit_code,
            timed_out=result.timed_out,
            duration_ms=result.duration_ms,
            revision=state.write_revision,
            output=result.output,
        )
        payload = _process_payload(result)
        payload["tested_revision"] = state.last_tested_revision
        return payload

    return [
        Tool("read_file_range", "Read a bounded line range from a known workspace file.", _range_schema(), read_file_range),
        Tool("git_status", "Inspect workspace Git status without modifying it.", _empty_schema(), git_status),
        Tool("git_diff", "Inspect the current unstaged Git diff without modifying it.", _empty_schema(), git_diff),
        Tool("request_plan_approval", "Request approval for an exact file scope before writing.", _plan_schema(), request_plan_approval),
        Tool("run_tests", "Run the user-configured test command; the model cannot change it.", _empty_schema(), run_tests),
    ]


def _require_text(arguments: Dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolError("{0} must be a non-empty string".format(key))
    return value


def _process_payload(result: ProcessResult) -> Dict[str, Any]:
    return {
        "argv": result.argv,
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "timed_out": result.timed_out,
        "output": result.output,
        "truncated": result.truncated,
    }


def _empty_schema() -> Dict[str, Any]:
    return {"type": "object", "properties": {}, "additionalProperties": False}


def _range_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "max_lines": {"type": "integer"},
        },
        "required": ["path"],
        "additionalProperties": False,
    }


def _plan_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "paths": {"type": "array", "items": {"type": "string"}},
            "test_summary": {"type": "string"},
        },
        "required": ["summary", "paths", "test_summary"],
        "additionalProperties": False,
    }
