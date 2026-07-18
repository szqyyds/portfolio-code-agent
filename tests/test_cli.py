from io import StringIO
from pathlib import Path

from nuc_router.cli import main
from nuc_router.trace import load_traces


ROOT = Path(__file__).resolve().parents[1]


def test_ask_mock_prints_decision_and_answer(capsys):
    code = main(["ask", "计算 6 * 7", "--provider", "mock"])

    output = capsys.readouterr().out
    assert code == 0
    assert "tool_call" in output
    assert "calculator" in output
    assert "42" in output


def test_ask_mock_executes_weather_for_chinese_city(capsys):
    code = main(["ask", "北京天气如何", "--provider", "mock"])

    output = capsys.readouterr().out
    assert code == 0
    assert "tool_call" in output
    assert "weather_lookup" in output
    assert "Beijing" in output
    assert "sunny" in output


def test_benchmark_mock_writes_report(tmp_path):
    code = main(
        [
            "benchmark",
            "--dataset",
            "datasets/p1/smoke.jsonl",
            "--policy",
            "prompt-gate",
            "--provider",
            "mock",
            "--output-dir",
            str(tmp_path),
        ]
    )

    assert code == 0
    assert list(tmp_path.glob("*.report.json"))


def test_compare_writes_requested_artifacts(tmp_path):
    assert main(["benchmark", "--provider", "mock", "--output-dir", str(tmp_path)]) == 0
    report = next(tmp_path.glob("*.report.json"))
    output = tmp_path / "comparison"

    code = main(["compare", str(report), "--output", str(output)])

    assert code == 0
    assert output.with_suffix(".csv").is_file()
    assert output.with_suffix(".md").is_file()


def test_demo_supports_status_and_trace_commands(tmp_path):
    trace_path = tmp_path / "demo.jsonl"
    stdout = StringIO()
    stdin = StringIO("/status\n/trace {0}\n计算 6 * 7\n/exit\n".format(trace_path))

    code = main(["demo", "--provider", "mock"], stdin=stdin, stdout=stdout)

    output = stdout.getvalue()
    assert code == 0
    assert "provider: mock" in output
    assert "trace: {0}".format(trace_path) in output
    assert "calculator" in output
    assert len(load_traces(trace_path)) == 1


def test_invalid_provider_returns_actionable_error(capsys):
    code = main(["ask", "hello", "--provider", "unknown"])

    captured = capsys.readouterr()
    assert code == 2
    assert "provider" in captured.err
    assert "mock" in captured.err


def test_ask_deepseek_without_api_key_returns_actionable_error(monkeypatch, capsys):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    code = main(["ask", "hello", "--provider", "deepseek"])

    captured = capsys.readouterr()
    assert code != 0
    assert "DEEPSEEK_API_KEY" in captured.err
    assert "mock" in captured.err
    assert "Traceback" not in captured.err


def test_compare_missing_report_returns_actionable_error(tmp_path, capsys):
    missing_report = tmp_path / "missing.report.json"

    code = main(["compare", str(missing_report)])

    captured = capsys.readouterr()
    assert code != 0
    assert "error:" in captured.err
    assert str(missing_report) in captured.err
    assert "Traceback" not in captured.err


def test_compare_malformed_report_returns_actionable_error(tmp_path, capsys):
    malformed_report = tmp_path / "malformed.report.json"
    malformed_report.write_text("{not valid JSON", encoding="utf-8")

    code = main(["compare", str(malformed_report)])

    captured = capsys.readouterr()
    assert code != 0
    assert "error:" in captured.err
    assert "Traceback" not in captured.err


def test_demo_trace_write_failure_returns_actionable_error(tmp_path, capsys):
    trace_directory = tmp_path / "trace-target"
    trace_directory.mkdir()
    stdout = StringIO()
    stdin = StringIO("/trace {0}\n计算 6 * 7\n".format(trace_directory))

    code = main(["demo", "--provider", "mock"], stdin=stdin, stdout=stdout)

    captured = capsys.readouterr()
    assert code != 0
    assert "error:" in captured.err
    assert str(trace_directory) in captured.err
    assert "Traceback" not in captured.err


def test_product_packaging_exposes_nuc_router_command():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    setup_py = (ROOT / "setup.py").read_text(encoding="utf-8")

    for content in (pyproject, setup_py):
        assert "nuc-router-lab" in content
        assert "0.1.0" in content
        assert "nuc-router" in content
        assert "nuc_router.cli:main" in content
