from pathlib import Path

from portfolio_agent.eval import load_cases, run_eval
from portfolio_agent.limits import RunLimits


FIXTURE = Path(__file__).parent / "fixtures" / "eval" / "basic.jsonl"


def test_load_cases_from_jsonl() -> None:
    cases = load_cases(FIXTURE)

    assert [case.name for case in cases] == ["hello", "readme-read"]
    assert cases[1].expect_tool_calls == ["read_file"]


def test_run_eval_passes_mock_cases(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("Portfolio eval fixture\n", encoding="utf-8")
    cases = load_cases(FIXTURE)

    summary = run_eval(
        cases,
        workspace=tmp_path,
        provider="mock",
        model="mock",
        allow_write=False,
        max_rounds=6,
        limits=RunLimits(),
    )

    assert summary.total == 2
    assert summary.passed == 2
    assert [attempt.passed for attempt in summary.attempts] == [True, True]
    assert summary.attempts[1].tool_calls == ["read_file"]


def test_run_eval_reports_failed_expectation(tmp_path: Path) -> None:
    case_path = tmp_path / "cases.jsonl"
    case_path.write_text(
        '{"name":"bad","task":"say hello","mock":true,"expect_contains":"not present"}\n',
        encoding="utf-8",
    )

    summary = run_eval(
        load_cases(case_path),
        workspace=tmp_path,
        provider="mock",
        model="mock",
        allow_write=False,
        max_rounds=6,
        limits=RunLimits(),
    )

    assert summary.total == 1
    assert summary.failed == 1
    assert "not present" in summary.attempts[0].error
