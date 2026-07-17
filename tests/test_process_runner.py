from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

import portfolio_agent.process_runner as process_runner
from portfolio_agent.errors import ToolError
from portfolio_agent.process_runner import RestrictedProcessRunner


def test_runner_executes_argv_without_shell(tmp_path: Path) -> None:
    result = RestrictedProcessRunner().run(
        [sys.executable, "-c", "print('ok')"],
        cwd=tmp_path,
        timeout_seconds=2,
    )

    assert result.exit_code == 0
    assert result.output.strip() == "ok"
    assert result.timed_out is False


def test_runner_rejects_empty_argv(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="non-empty argv"):
        RestrictedProcessRunner().run([], cwd=tmp_path, timeout_seconds=1)


def test_runner_rejects_a_bare_string_argv(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="non-empty argv list"):
        RestrictedProcessRunner().run("echo ok", cwd=tmp_path, timeout_seconds=1)  # type: ignore[arg-type]


def test_runner_rejects_non_posix_before_launch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_launched(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not launch on an unsupported platform")

    monkeypatch.setattr(process_runner, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(process_runner.subprocess, "Popen", fail_if_launched)

    with pytest.raises(ToolError, match="POSIX"):
        RestrictedProcessRunner().run(
            [sys.executable, "-c", "print('ok')"],
            cwd=tmp_path,
            timeout_seconds=1,
        )


def test_runner_times_out_and_stops_process(tmp_path: Path) -> None:
    result = RestrictedProcessRunner().run(
        [sys.executable, "-c", "import time; time.sleep(2)"],
        cwd=tmp_path,
        timeout_seconds=0.05,
    )

    assert result.timed_out is True
    assert result.exit_code is None


def test_runner_truncates_large_output(tmp_path: Path) -> None:
    result = RestrictedProcessRunner(max_output_bytes=20, max_output_lines=3).run(
        [sys.executable, "-c", "print('line\\n' * 20)"],
        cwd=tmp_path,
        timeout_seconds=2,
    )

    assert result.truncated is True
    assert "output truncated" in result.output.lower()
