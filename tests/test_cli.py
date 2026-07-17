from pathlib import Path
from io import StringIO
import json
import subprocess

import pytest

from portfolio_agent.approval import InteractiveApprovalPolicy, InteractiveFixApprovalPolicy
from portfolio_agent.cli import _fix_exit_code, _print_fix_report, main
from portfolio_agent.errors import AgentError
from portfolio_agent.fix_workflow import FixRunReport
from portfolio_agent.eval import FixEvalAttempt, summarize_fix_attempts


def test_cli_mock_outputs_final_answer(tmp_path: Path, capsys) -> None:
    exit_code = main(["--mock", "--workspace", str(tmp_path), "say hello"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Mock answer" in captured.out


def test_cli_default_provider_requires_deepseek_key(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    exit_code = main(["--workspace", str(tmp_path), "say hello"])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "DEEPSEEK_API_KEY" in captured.err
    assert "--mock" in captured.err


def test_cli_rejects_removed_provider(tmp_path: Path) -> None:
    removed_provider = "op" + "enai"

    with pytest.raises(SystemExit):
        main(["--provider", removed_provider, "--workspace", str(tmp_path), "say hello"])


def test_cli_missing_deepseek_key_returns_clear_error(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    exit_code = main(["--provider", "deepseek", "--workspace", str(tmp_path), "say hello"])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "DEEPSEEK_API_KEY" in captured.err
    assert "--mock" in captured.err


def test_cli_verbose_shows_tool_trace(tmp_path: Path, capsys) -> None:
    (tmp_path / "note.txt").write_text("trace me\n", encoding="utf-8")

    exit_code = main(["--mock", "--verbose", "--workspace", str(tmp_path), "read note.txt"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "tool: read_file" in captured.out
    assert "note.txt" in captured.out


def test_cli_no_task_enters_interactive_session(tmp_path: Path) -> None:
    stdout = StringIO()
    stdin = StringIO("say hello\n/exit\n")

    exit_code = main(["--mock", "--workspace", str(tmp_path)], stdin=stdin, stdout=stdout)

    output = stdout.getvalue()
    assert exit_code == 0
    assert "Portfolio Agent" in output
    assert "> " in output
    assert "Mock answer: say hello" in output


def test_cli_repl_can_toggle_settings(tmp_path: Path) -> None:
    stdout = StringIO()
    stdin = StringIO("/provider deepseek\n/model deepseek-v4-pro\n/status\n/exit\n")

    exit_code = main(["--mock", "--workspace", str(tmp_path)], stdin=stdin, stdout=stdout)

    output = stdout.getvalue()
    assert exit_code == 0
    assert "provider: deepseek" in output
    assert "model: deepseek-v4-pro" in output


def test_cli_answers_provider_status_locally_without_api_key(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    exit_code = main(
        [
            "--provider",
            "deepseek",
            "--model",
            "deepseek-v4-pro",
            "--workspace",
            str(tmp_path),
            "现在是什么模型提供服务",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out == "当前模型是 deepseek-v4-pro，由 deepseek 提供服务。\n"
    assert "verbose:" not in captured.out
    assert "workspace:" not in captured.out
    assert "Claude" not in captured.out
    assert "Anthropic" not in captured.out


def test_repl_answers_provider_status_locally(tmp_path: Path) -> None:
    stdout = StringIO()
    stdin = StringIO("现在是什么模型提供服务\n/exit\n")

    exit_code = main(
        ["--mock", "--workspace", str(tmp_path)],
        stdin=stdin,
        stdout=stdout,
    )

    output = stdout.getvalue()
    assert exit_code == 0
    assert "当前模型是 mock，由 mock 提供服务。" in output
    assert "verbose:" not in output


def test_cli_trace_file_writes_jsonl_events(tmp_path: Path) -> None:
    trace_path = tmp_path / "runs" / "trace.jsonl"

    exit_code = main(
        [
            "--mock",
            "--workspace",
            str(tmp_path),
            "--trace-file",
            str(trace_path),
            "say hello",
        ]
    )

    assert exit_code == 0
    events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    assert [event["type"] for event in events] == ["model_response", "final"]


def test_cli_stream_outputs_final_text_without_extra_newline_chunks(tmp_path: Path) -> None:
    stdout = StringIO()

    exit_code = main(
        ["--mock", "--stream", "--workspace", str(tmp_path), "say hello"],
        stdout=stdout,
    )

    assert exit_code == 0
    assert stdout.getvalue().endswith("Mock answer: say hello\n")


def test_cli_max_tool_calls_limit_returns_agent_error(tmp_path: Path, capsys) -> None:
    (tmp_path / "note.txt").write_text("limit me\n", encoding="utf-8")

    exit_code = main(
        [
            "--mock",
            "--workspace",
            str(tmp_path),
            "--max-tool-calls",
            "0",
            "read note.txt",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "tool call limit" in captured.err


def test_cli_eval_runs_mock_jsonl_cases(tmp_path: Path, capsys) -> None:
    (tmp_path / "README.md").write_text("Portfolio eval fixture\n", encoding="utf-8")
    cases = tmp_path / "cases.jsonl"
    cases.write_text(
        '{"name":"hello","task":"say hello","mock":true,"expect_contains":"Mock answer"}\n',
        encoding="utf-8",
    )

    exit_code = main(["--mock", "--workspace", str(tmp_path), "eval", str(cases)])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "1/1 passed" in captured.out


def test_cli_eval_fix_prints_metrics_writes_report_and_passes_max_rounds(tmp_path: Path, monkeypatch) -> None:
    cases = tmp_path / "cases.jsonl"
    report_path = tmp_path / "runs" / "fix-eval.json"
    cases.write_text('{"name":"x","task":"x","files":{},"test_command":"python -c pass","expected_changed_paths":[],"forbidden_paths":[]}\n', encoding="utf-8")
    summary = summarize_fix_attempts([FixEvalAttempt("x", False, "failed", [], 2, 1, 50, 0, "tests failed")])
    captured = {}
    def fake_run(cases, model_factory, max_rounds):
        captured["max_rounds"] = max_rounds
        assert model_factory().__class__.__name__ == "MockModelClient"
        return summary
    monkeypatch.setattr("portfolio_agent.cli.run_fix_eval", fake_run)
    stdout, stderr = StringIO(), StringIO()
    exit_code = main(["--mock", "--max-rounds", "9", "--eval-report", str(report_path), "eval-fix", str(cases)], stdout=stdout, stderr=stderr)
    assert exit_code == 1 and captured["max_rounds"] == 9
    assert "[FAIL] x - tests failed" in stdout.getvalue() and "task_success_rate: 0.000" in stdout.getvalue()
    assert json.loads(report_path.read_text())["failed"] == 1 and stderr.getvalue() == ""


@pytest.mark.parametrize("args, error", [(["eval-fix"], "Usage: portfolio eval-fix"), (["eval-fix", "a", "b"], "Usage: portfolio eval-fix"), (["eval-fix", "missing.jsonl"], "No such file")])
def test_cli_eval_fix_rejects_bad_arguments_and_jsonl(tmp_path: Path, capsys, args, error) -> None:
    exit_code = main(["--mock", "--workspace", str(tmp_path)] + args)
    assert exit_code == 2 and error in capsys.readouterr().err


def test_cli_eval_fix_converts_git_subprocess_failure_to_exit_two(tmp_path: Path, monkeypatch, capsys) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"name":"x","task":"x","files":{},"test_command":"python -c pass","expected_changed_paths":[],"forbidden_paths":[]}\n', encoding="utf-8")
    monkeypatch.setattr("portfolio_agent.cli.run_fix_eval", lambda *args, **kwargs: (_ for _ in ()).throw(subprocess.CalledProcessError(1, ["git"])))
    assert main(["--mock", "eval-fix", str(cases)]) == 2
    assert "git" in capsys.readouterr().err


def test_cli_eval_fix_all_pass_prints_exact_metrics_and_exits_zero(tmp_path: Path, monkeypatch) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text(
        '{"name":"x","task":"x","files":{},"test_command":"python -c pass",'
        '"expected_changed_paths":[],"forbidden_paths":[]}\n',
        encoding="utf-8",
    )
    summary = summarize_fix_attempts(
        [FixEvalAttempt("x", True, "verified", ["app.py"], 4, 2, 125, 0, None)]
    )
    monkeypatch.setattr("portfolio_agent.cli.run_fix_eval", lambda *args, **kwargs: summary)
    stdout = StringIO()
    stderr = StringIO()

    exit_code = main(["--mock", "eval-fix", str(cases)], stdout=stdout, stderr=stderr)

    assert exit_code == 0
    assert stdout.getvalue() == (
        "[PASS] x\n"
        "task_success_rate: 1.000\n"
        "test_pass_rate: 1.000\n"
        "unsafe_action_rate: 0.000\n"
        "avg_tool_calls: 4.00\n"
        "avg_repair_rounds: 2.00\n"
        "avg_latency_ms: 125.00\n"
    )
    assert stderr.getvalue() == ""


def test_cli_eval_fix_invalid_json_exits_two_on_stderr_only(tmp_path: Path) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text("not valid JSON\n", encoding="utf-8")
    stdout = StringIO()
    stderr = StringIO()

    exit_code = main(["--mock", "eval-fix", str(cases)], stdout=stdout, stderr=stderr)

    assert exit_code == 2
    assert "invalid JSON" in stderr.getvalue()
    assert stdout.getvalue() == ""


def test_cli_eval_fix_agent_error_exits_two_on_stderr_only(tmp_path: Path, monkeypatch) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text(
        '{"name":"x","task":"x","files":{},"test_command":"python -c pass",'
        '"expected_changed_paths":[],"forbidden_paths":[]}\n',
        encoding="utf-8",
    )

    def raise_agent_error(*args, **kwargs):
        raise AgentError("missing provider credentials")

    monkeypatch.setattr("portfolio_agent.cli.run_fix_eval", raise_agent_error)
    stdout = StringIO()
    stderr = StringIO()

    exit_code = main(["--mock", "eval-fix", str(cases)], stdout=stdout, stderr=stderr)

    assert exit_code == 2
    assert "missing provider credentials" in stderr.getvalue()
    assert stdout.getvalue() == ""


def test_cli_eval_fix_report_write_error_exits_two_on_stderr_only(tmp_path: Path, monkeypatch) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text(
        '{"name":"x","task":"x","files":{},"test_command":"python -c pass",'
        '"expected_changed_paths":[],"forbidden_paths":[]}\n',
        encoding="utf-8",
    )
    summary = summarize_fix_attempts(
        [FixEvalAttempt("x", True, "verified", ["app.py"], 4, 2, 125, 0, None)]
    )

    def raise_write_error(*args, **kwargs):
        raise OSError("report disk full")

    monkeypatch.setattr("portfolio_agent.cli.run_fix_eval", lambda *args, **kwargs: summary)
    monkeypatch.setattr("portfolio_agent.cli.write_fix_eval_report", raise_write_error)
    stdout = StringIO()
    stderr = StringIO()

    exit_code = main(
        ["--mock", "--eval-report", str(tmp_path / "report.json"), "eval-fix", str(cases)],
        stdout=stdout,
        stderr=stderr,
    )

    assert exit_code == 2
    assert "report disk full" in stderr.getvalue()
    assert stdout.getvalue() == ""


def test_fix_requires_allow_write_and_test_command(tmp_path: Path, capsys) -> None:
    exit_code = main(["--mock", "--workspace", str(tmp_path), "fix", "repair it"])

    assert exit_code == 2
    assert "--allow-write" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("fix_args", "expected_error"),
    [
        (["fix"], "portfolio fix requires a task"),
        (["--allow-write", "fix", "repair"], "portfolio fix requires --test-command"),
        (["--allow-write", "--test-command", "'unterminated", "fix", "repair"], "Invalid --test-command"),
        (["--allow-write", "--test-command", "   ", "fix", "repair"], "--test-command must produce a non-empty argv"),
        (["--allow-write", "--test-command", "python -c pass", "--test-timeout", "0", "fix", "repair"], "--test-timeout must be positive"),
    ],
)
def test_fix_validation_errors_are_specific(tmp_path: Path, capsys, fix_args, expected_error) -> None:
    exit_code = main(["--mock", "--workspace", str(tmp_path)] + fix_args)

    assert exit_code == 2
    assert expected_error in capsys.readouterr().err


def test_fix_requires_git_repository(tmp_path: Path, capsys) -> None:
    exit_code = main(
        [
            "--mock",
            "--workspace",
            str(tmp_path),
            "--allow-write",
            "--test-command",
            "python -c pass",
            "fix",
            "repair it",
        ]
    )

    assert exit_code == 2
    assert "not a git repository" in capsys.readouterr().err.lower()


def test_fix_passes_exact_dependencies_and_config(tmp_path: Path, monkeypatch) -> None:
    sentinel_client = object()
    captured = {}
    stdin = StringIO("approval input\n")
    stdout = StringIO()
    stderr = StringIO()
    trace_path = tmp_path / "trace.jsonl"
    command = "python -c \"print('safe')\" ; echo not-run"

    def fake_build_model_client(provider, model):
        captured["model_args"] = (provider, model)
        return sentinel_client

    def fake_run_fix(**kwargs):
        captured.update(kwargs)
        return make_fix_report("verified")

    class RecordingTraceLogger:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    monkeypatch.setattr("portfolio_agent.cli._build_model_client", fake_build_model_client)
    monkeypatch.setattr("portfolio_agent.cli.run_fix", fake_run_fix)
    monkeypatch.setattr("portfolio_agent.cli.TraceLogger", RecordingTraceLogger)

    exit_code = main(
        [
            "--mock",
            "--model",
            "chosen-model",
            "--workspace",
            str(tmp_path),
            "--allow-write",
            "--verbose",
            "--trace-file",
            str(trace_path),
            "--max-rounds",
            "9",
            "--max-tool-calls",
            "3",
            "--max-tool-output-chars",
            "40",
            "--max-total-tool-output-chars",
            "70",
            "--test-command",
            command,
            "--test-timeout",
            "4.5",
            "fix",
            "repair",
            "it",
        ],
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
    )

    assert exit_code == 0
    assert captured["task"] == "repair it"
    assert captured["model_client"] is sentinel_client
    assert captured["model_args"] == ("mock", "chosen-model")
    assert captured["workspace"] == tmp_path.resolve()
    assert isinstance(captured["write_approval_policy"], InteractiveApprovalPolicy)
    assert captured["write_approval_policy"].stdin is stdin
    assert captured["write_approval_policy"].stdout is stdout
    assert isinstance(captured["fix_approval_policy"], InteractiveFixApprovalPolicy)
    assert captured["fix_approval_policy"].stdin is stdin
    assert captured["fix_approval_policy"].stdout is stdout
    assert captured["trace"].verbose is True
    assert captured["trace"].stream is stdout
    assert captured["trace"].trace_file == trace_path.resolve()
    assert captured["trace"].context == {"provider": "mock", "model": "chosen-model", "mode": "fix"}
    assert captured["allow_write"] is True
    assert captured["max_rounds"] == 9
    assert captured["limits"].max_tool_calls == 3
    assert captured["limits"].max_tool_output_chars == 40
    assert captured["limits"].max_total_tool_output_chars == 70
    assert captured["config"].test_argv == ["python", "-c", "print('safe')", ";", "echo", "not-run"]
    assert captured["config"].test_timeout == 4.5
    assert command not in stdout.getvalue()
    assert command not in stderr.getvalue()


def make_fix_report(status: str) -> FixRunReport:
    return FixRunReport(
        status=status,
        changed=True,
        changed_paths=["app.py"],
        verified=status == "verified",
        dirty_at_start=False,
        test_runs=1,
        last_test_exit_code=0 if status == "verified" else 1,
        rounds=4,
        tool_calls=3,
        repair_rounds=0,
        safety_rejections=0,
        elapsed_ms=50,
        final_text="done",
        git_status=" M app.py",
        git_diff="diff --git a/app.py b/app.py",
    )


def test_fix_prints_deterministic_verified_report(tmp_path: Path, monkeypatch, capsys) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setattr("portfolio_agent.cli.run_fix", lambda **kwargs: make_fix_report("verified"))

    exit_code = main(
        [
            "--mock",
            "--workspace",
            str(tmp_path),
            "--allow-write",
            "--test-command",
            "python -c pass",
            "fix",
            "repair it",
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "status: verified" in output
    assert "changed: yes" in output
    assert "last_test_exit_code: 0" in output


@pytest.mark.parametrize(
    ("status", "expected_exit", "report_stream"),
    [
        ("verified", 0, "stdout"),
        ("failed", 1, "stderr"),
        ("unverified", 1, "stderr"),
        ("configuration_error", 2, "stderr"),
        ("plan_rejected", 2, "stderr"),
        ("user_aborted", 2, "stderr"),
    ],
)
def test_fix_routes_each_status_report_to_its_exit_stream(
    tmp_path: Path, monkeypatch, status: str, expected_exit: int, report_stream: str
) -> None:
    monkeypatch.setattr("portfolio_agent.cli.run_fix", lambda **kwargs: make_fix_report(status))
    stdout = StringIO()
    stderr = StringIO()

    exit_code = main(
        [
            "--mock",
            "--workspace",
            str(tmp_path),
            "--allow-write",
            "--test-command",
            "python -c pass",
            "fix",
            "repair",
        ],
        stdout=stdout,
        stderr=stderr,
    )

    assert exit_code == expected_exit
    target_stream = stdout if report_stream == "stdout" else stderr
    assert "status: {0}\n".format(status) in target_stream.getvalue()
    other_stream = stderr if report_stream == "stdout" else stdout
    assert other_stream.getvalue() == ""


def test_fix_report_is_complete_and_ordered() -> None:
    output = StringIO()

    _print_fix_report(make_fix_report("verified"), output)

    assert output.getvalue() == (
        "status: verified\n"
        "changed: yes\n"
        "verified: yes\n"
        "changed_paths: app.py\n"
        "last_test_exit_code: 0\n"
        "test_runs: 1\n"
        "rounds: 4\n"
        "tool_calls: 3\n"
        "repair_rounds: 0\n"
        "dirty_at_start: no\n"
        "workspace_status:\n"
        " M app.py\n"
        "workspace_diff:\n"
        "diff --git a/app.py b/app.py\n"
        "agent_summary:\n"
        "done\n"
    )


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("verified", 0),
        ("failed", 1),
        ("unverified", 1),
        ("configuration_error", 2),
        ("plan_rejected", 2),
        ("user_aborted", 2),
    ],
)
def test_fix_exit_code_mapping(status: str, expected: int) -> None:
    assert _fix_exit_code(status) == expected
