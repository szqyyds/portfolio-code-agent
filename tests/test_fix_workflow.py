from pathlib import Path
import subprocess
import sys
from typing import Optional

from portfolio_agent.approval import StaticApprovalPolicy, StaticFixApprovalPolicy
from portfolio_agent import fix_workflow
from portfolio_agent.errors import ToolError
from portfolio_agent.fix_workflow import FixConfig, FixRunReport, run_fix
from portfolio_agent.limits import RunLimits
from portfolio_agent.model_client import MockModelClient, ModelResult, ToolCall
from portfolio_agent.process_runner import ProcessResult, RestrictedProcessRunner
from portfolio_agent.trace import TraceLogger


def init_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "app.py").write_text("VALUE = 'bad'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "app.py"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "initial",
        ],
        check=True,
    )


def run_workflow(
    tmp_path: Path,
    model: MockModelClient,
    trace: Optional[TraceLogger] = None,
) -> FixRunReport:
    return run_fix(
        task="fix value",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=trace or TraceLogger(verbose=False),
        allow_write=True,
        max_rounds=8,
        limits=RunLimits(max_tool_calls=8),
        config=FixConfig(
            [sys.executable, "-c", "import app; raise SystemExit(app.VALUE != 'good')"],
            2,
        ),
    )


def successful_model() -> MockModelClient:
    return MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {
                            "summary": "fix value",
                            "paths": ["app.py"],
                            "test_summary": "configured check",
                        },
                    )
                ]
            ),
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "patch",
                        "patch_file",
                        {"path": "app.py", "old_text": "'bad'", "new_text": "'good'"},
                    )
                ]
            ),
            ModelResult(tool_calls=[ToolCall("test", "run_tests", {})]),
            ModelResult(text="Fixed and verified."),
        ]
    )


def test_non_git_workspace_returns_configuration_error(tmp_path: Path) -> None:
    report = run_fix(
        task="fix",
        model_client=MockModelClient(),
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=TraceLogger(verbose=False),
        allow_write=True,
        max_rounds=4,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert isinstance(report, FixRunReport)
    assert report.status == "configuration_error"
    assert report.changed is False
    assert report.verified is False


def test_initial_snapshot_exception_records_configuration_summary(tmp_path: Path, monkeypatch) -> None:
    class FailInitialRunner:
        def run(self, argv, cwd, timeout_seconds):
            raise ToolError("initial git unavailable")

    monkeypatch.setattr(fix_workflow, "RestrictedProcessRunner", FailInitialRunner)
    trace = TraceLogger(verbose=False)

    report = run_fix(
        task="fix",
        model_client=MockModelClient(),
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=trace,
        allow_write=True,
        max_rounds=4,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert report.status == "configuration_error"
    assert any(
        event.get("type") == "run_summary" and event.get("status") == "configuration_error"
        for event in trace.events
    )


def test_clean_workflow_returns_verified_report(tmp_path: Path) -> None:
    init_repo(tmp_path)
    trace = TraceLogger(verbose=False)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {
                            "summary": "fix value",
                            "paths": ["app.py"],
                            "test_summary": "configured check",
                        },
                    )
                ]
            ),
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "patch",
                        "patch_file",
                        {"path": "app.py", "old_text": "'bad'", "new_text": "'good'"},
                    )
                ]
            ),
            ModelResult(tool_calls=[ToolCall("test", "run_tests", {})]),
            ModelResult(text="Fixed and verified."),
        ]
    )

    report = run_workflow(tmp_path, model, trace)

    assert report.status == "verified"
    assert report.changed is True
    assert report.changed_paths == ["app.py"]
    assert report.verified is True
    assert report.last_test_exit_code == 0
    assert "app.py" in report.git_status
    assert [
        event["revision"] for event in trace.events if event.get("type") == "write_revision_changed"
    ] == [1]


def test_dirty_workspace_rejection_returns_user_aborted(tmp_path: Path) -> None:
    init_repo(tmp_path)
    (tmp_path / "app.py").write_text("dirty\n", encoding="utf-8")

    report = run_fix(
        task="fix",
        model_client=MockModelClient(),
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(dirty_workspace=False),
        trace=TraceLogger(verbose=False),
        allow_write=True,
        max_rounds=4,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert report.status == "user_aborted"
    assert report.dirty_at_start is True


def test_plan_rejection_returns_plan_rejected(tmp_path: Path) -> None:
    init_repo(tmp_path)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {
                            "summary": "fix",
                            "paths": ["app.py"],
                            "test_summary": "configured check",
                        },
                    )
                ]
            )
        ]
    )

    report = run_fix(
        task="fix",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(plan=False),
        trace=TraceLogger(verbose=False),
        allow_write=True,
        max_rounds=4,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert report.status == "plan_rejected"
    assert report.changed is False


def test_failed_current_test_at_budget_reports_failed_repair_round(tmp_path: Path) -> None:
    init_repo(tmp_path)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {
                            "summary": "fix",
                            "paths": ["app.py"],
                            "test_summary": "configured check",
                        },
                    )
                ]
            ),
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "patch",
                        "patch_file",
                        {"path": "app.py", "old_text": "'bad'", "new_text": "'still_bad'"},
                    )
                ]
            ),
            ModelResult(tool_calls=[ToolCall("test", "run_tests", {})]),
            ModelResult(text="done"),
        ]
    )

    report = run_fix(
        task="fix",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=TraceLogger(verbose=False),
        allow_write=True,
        max_rounds=4,
        limits=RunLimits(max_tool_calls=8),
        config=FixConfig([sys.executable, "-c", "raise SystemExit(1)"], 2),
    )

    assert report.status == "failed"
    assert report.last_test_exit_code == 1
    assert report.repair_rounds == 1


def test_passing_without_write_does_not_claim_change(tmp_path: Path) -> None:
    init_repo(tmp_path)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {
                            "summary": "verify current behavior",
                            "paths": ["app.py"],
                            "test_summary": "configured check",
                        },
                    )
                ]
            ),
            ModelResult(tool_calls=[ToolCall("test", "run_tests", {})]),
            ModelResult(text="already passes"),
        ]
    )

    report = run_fix(
        task="verify",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=TraceLogger(verbose=False),
        allow_write=True,
        max_rounds=4,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert report.status == "verified"
    assert report.verified is True
    assert report.changed is False
    assert report.changed_paths == []


def test_final_snapshot_exception_returns_configuration_error(tmp_path: Path, monkeypatch) -> None:
    init_repo(tmp_path)
    real_runner = RestrictedProcessRunner()

    class FailFinalStatusRunner:
        def __init__(self) -> None:
            self.status_calls = 0

        def run(self, argv, cwd, timeout_seconds):
            if argv[:3] == ["git", "status", "--porcelain"]:
                self.status_calls += 1
                if self.status_calls == 2:
                    raise ToolError("final status unavailable")
            return real_runner.run(argv, cwd, timeout_seconds)

    monkeypatch.setattr(fix_workflow, "RestrictedProcessRunner", FailFinalStatusRunner)

    report = run_workflow(tmp_path, successful_model())

    assert report.status == "configuration_error"
    assert report.verified is False
    assert "final status unavailable" in report.final_text


def test_nonzero_final_diff_returns_configuration_error(tmp_path: Path, monkeypatch) -> None:
    init_repo(tmp_path)
    real_runner = RestrictedProcessRunner()

    class FailFinalDiffRunner:
        def run(self, argv, cwd, timeout_seconds):
            if argv[:2] == ["git", "diff"]:
                return ProcessResult(list(argv), 2, 1, False, "final diff failed", False)
            return real_runner.run(argv, cwd, timeout_seconds)

    monkeypatch.setattr(fix_workflow, "RestrictedProcessRunner", FailFinalDiffRunner)

    report = run_workflow(tmp_path, successful_model())

    assert report.status == "configuration_error"
    assert report.verified is False
    assert "final diff failed" in report.final_text


def test_nonzero_final_status_returns_configuration_error(tmp_path: Path, monkeypatch) -> None:
    init_repo(tmp_path)
    real_runner = RestrictedProcessRunner()

    class NonzeroFinalStatusRunner:
        def __init__(self) -> None:
            self.status_calls = 0

        def run(self, argv, cwd, timeout_seconds):
            if argv[:3] == ["git", "status", "--porcelain"]:
                self.status_calls += 1
                if self.status_calls == 2:
                    return ProcessResult(list(argv), 2, 1, False, "final status failed", False)
            return real_runner.run(argv, cwd, timeout_seconds)

    monkeypatch.setattr(fix_workflow, "RestrictedProcessRunner", NonzeroFinalStatusRunner)

    report = run_workflow(tmp_path, successful_model())

    assert report.status == "configuration_error"
    assert report.verified is False
    assert "final status failed" in report.final_text


def test_final_diff_exception_returns_configuration_error(tmp_path: Path, monkeypatch) -> None:
    init_repo(tmp_path)
    real_runner = RestrictedProcessRunner()

    class FailFinalDiffRunner:
        def run(self, argv, cwd, timeout_seconds):
            if argv[:2] == ["git", "diff"]:
                raise ToolError("final diff unavailable")
            return real_runner.run(argv, cwd, timeout_seconds)

    monkeypatch.setattr(fix_workflow, "RestrictedProcessRunner", FailFinalDiffRunner)

    report = run_workflow(tmp_path, successful_model())

    assert report.status == "configuration_error"
    assert report.verified is False
    assert "final diff unavailable" in report.final_text


def test_same_content_write_does_not_claim_change_or_revision(tmp_path: Path) -> None:
    init_repo(tmp_path)
    trace = TraceLogger(verbose=False)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {"summary": "verify", "paths": ["app.py"], "test_summary": "check"},
                    )
                ]
            ),
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "write",
                        "write_file",
                        {"path": "app.py", "content": "VALUE = 'bad'\n", "overwrite": True},
                    )
                ]
            ),
            ModelResult(tool_calls=[ToolCall("test", "run_tests", {})]),
            ModelResult(text="verified"),
        ]
    )

    report = run_fix(
        task="verify",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=trace,
        allow_write=True,
        max_rounds=6,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert report.status == "verified"
    assert report.changed is False
    assert report.changed_paths == []
    assert not any(event.get("type") == "write_revision_changed" for event in trace.events)


def test_change_then_revert_has_no_final_delta(tmp_path: Path) -> None:
    init_repo(tmp_path)
    trace = TraceLogger(verbose=False)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {"summary": "try and revert", "paths": ["app.py"], "test_summary": "check"},
                    )
                ]
            ),
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "first",
                        "patch_file",
                        {"path": "app.py", "old_text": "'bad'", "new_text": "'good'"},
                    )
                ]
            ),
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "revert",
                        "patch_file",
                        {"path": "app.py", "old_text": "'good'", "new_text": "'bad'"},
                    )
                ]
            ),
            ModelResult(tool_calls=[ToolCall("test", "run_tests", {})]),
            ModelResult(text="verified"),
        ]
    )

    report = run_fix(
        task="try",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=trace,
        allow_write=True,
        max_rounds=7,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert report.status == "verified"
    assert report.changed is False
    assert report.changed_paths == []
    assert [
        event["revision"] for event in trace.events if event.get("type") == "write_revision_changed"
    ] == [1, 2]


def test_configured_test_revert_is_reflected_in_final_delta(tmp_path: Path) -> None:
    init_repo(tmp_path)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {"summary": "fix", "paths": ["app.py"], "test_summary": "check"},
                    )
                ]
            ),
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "patch",
                        "patch_file",
                        {"path": "app.py", "old_text": "'bad'", "new_text": "'good'"},
                    )
                ]
            ),
            ModelResult(tool_calls=[ToolCall("test", "run_tests", {})]),
            ModelResult(text="verified"),
        ]
    )
    test_code = "from pathlib import Path; Path('app.py').write_text(\"VALUE = 'bad'\\n\")"

    report = run_fix(
        task="fix",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(),
        trace=TraceLogger(verbose=False),
        allow_write=True,
        max_rounds=6,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", test_code], 2),
    )

    assert report.status == "verified"
    assert report.changed is False
    assert report.changed_paths == []


def test_reused_trace_counts_only_current_run_events(tmp_path: Path) -> None:
    init_repo(tmp_path)
    trace = TraceLogger(verbose=False)
    trace.record("model_response", round=99, text="prior")
    trace.record("tool_call", round=99, name="read_file", output={"ok": True})
    trace.record("test_end", round=99, exit_code=1)
    model = MockModelClient(
        script=[
            ModelResult(
                tool_calls=[
                    ToolCall(
                        "plan",
                        "request_plan_approval",
                        {"summary": "fix", "paths": ["app.py"], "test_summary": "check"},
                    )
                ]
            )
        ]
    )

    report = run_fix(
        task="fix",
        model_client=model,
        workspace=tmp_path,
        write_approval_policy=StaticApprovalPolicy(True),
        fix_approval_policy=StaticFixApprovalPolicy(plan=False),
        trace=trace,
        allow_write=True,
        max_rounds=4,
        limits=RunLimits(),
        config=FixConfig([sys.executable, "-c", "pass"], 2),
    )

    assert report.status == "plan_rejected"
    assert report.rounds == 1
    assert report.tool_calls == 0
    assert report.repair_rounds == 0
