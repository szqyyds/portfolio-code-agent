from pathlib import Path
from io import StringIO
import json

import pytest

from portfolio_agent.cli import main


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
