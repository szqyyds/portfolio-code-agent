from dataclasses import replace

import pytest

from nuc_router.metrics import evaluate
from nuc_router.schemas import Action, Decision, RunTrace, TaskCase


def make_case(case_id, action, tool_name=None):
    return TaskCase(
        case_id=case_id,
        query="query " + case_id,
        expected_action=action,
        expected_tool_name=tool_name,
        gold_arguments={"expression": "1 + 1"} if tool_name else {},
    )


def make_trace(case, action, tool_name=None, success=True):
    answer = "answer" if action is Action.DIRECT_ANSWER else ""
    reason = "reason" if action in (Action.REQUEST_INFO, Action.CANNOT_ANSWER) else ""
    return RunTrace(
        task_id=case.id,
        task=case.query,
        dataset_id="test",
        decision=Decision(
            action=action,
            answer=answer,
            reason=reason,
            tool_name=tool_name,
        ),
        success=success,
        schema_tokens=10,
        input_tokens=20,
        output_tokens=4,
        decision_latency_ms=3,
        tool_latency_ms=2,
        total_latency_ms=5,
    )


def test_metrics_compute_tool_decision_errors():
    cases = [
        make_case("direct", Action.DIRECT_ANSWER),
        make_case("info", Action.REQUEST_INFO),
        make_case("tool-ok", Action.TOOL_CALL, "calculator"),
        make_case("tool-missed", Action.TOOL_CALL, "weather_lookup"),
    ]
    traces = [
        make_trace(cases[0], Action.DIRECT_ANSWER),
        make_trace(cases[1], Action.TOOL_CALL, "ghost", success=False),
        make_trace(cases[2], Action.TOOL_CALL, "calculator"),
        make_trace(cases[3], Action.DIRECT_ANSWER),
    ]
    traces[1] = replace(
        traces[1],
        decision=replace(traces[1].decision, error_code="tool_hallucination"),
    )

    report = evaluate(cases, traces)

    assert report.sample_count == 4
    assert report.action_accuracy == pytest.approx(0.5)
    assert report.macro_f1 == pytest.approx(7 / 24)
    assert report.unnecessary_call_rate == pytest.approx(0.5)
    assert report.missed_call_rate == pytest.approx(0.5)
    assert report.tool_hallucination_rate == pytest.approx(0.5)
    assert report.tool_selection_accuracy == pytest.approx(0.5)
    assert report.task_success_rate == pytest.approx(0.5)


def test_metrics_average_tokens_and_latency_over_all_samples():
    cases = [make_case("one", Action.DIRECT_ANSWER), make_case("two", Action.DIRECT_ANSWER)]
    traces = [
        make_trace(cases[0], Action.DIRECT_ANSWER),
        replace(
            make_trace(cases[1], Action.DIRECT_ANSWER),
            schema_tokens=30,
            input_tokens=40,
            output_tokens=8,
            decision_latency_ms=7,
            tool_latency_ms=4,
            total_latency_ms=11,
        ),
    ]

    report = evaluate(cases, traces)

    assert report.avg_schema_tokens == 20.0
    assert report.avg_input_tokens == 30.0
    assert report.avg_output_tokens == 6.0
    assert report.avg_decision_latency_ms == 5.0
    assert report.avg_tool_latency_ms == 3.0
    assert report.avg_total_latency_ms == 8.0


def test_zero_denominator_metrics_are_zero():
    report = evaluate([], [])

    assert report.sample_count == 0
    assert report.action_accuracy == 0.0
    assert report.macro_f1 == 0.0
    assert report.unnecessary_call_rate == 0.0
    assert report.missed_call_rate == 0.0
    assert report.tool_selection_accuracy == 0.0
    assert report.task_success_rate == 0.0


def test_tool_hallucination_rate_is_zero_without_tool_selection_attempts():
    case = make_case("direct", Action.DIRECT_ANSWER)

    report = evaluate([case], [make_trace(case, Action.DIRECT_ANSWER)])

    assert report.tool_hallucination_rate == 0.0


def test_tool_hallucination_error_counts_as_a_tool_selection_attempt():
    cases = [
        make_case("hallucination", Action.DIRECT_ANSWER),
        make_case("direct", Action.DIRECT_ANSWER),
    ]
    hallucination = make_trace(
        cases[0], Action.CANNOT_ANSWER, success=False
    )
    hallucination = replace(
        hallucination,
        decision=replace(
            hallucination.decision, error_code="tool_hallucination"
        ),
    )

    report = evaluate(
        cases,
        [hallucination, make_trace(cases[1], Action.DIRECT_ANSWER)],
    )

    assert report.tool_hallucination_rate == 1.0


def test_evaluate_rejects_missing_or_unknown_traces():
    case = make_case("one", Action.DIRECT_ANSWER)

    with pytest.raises(ValueError, match="exactly one trace"):
        evaluate([case], [])

    unknown = make_trace(case, Action.DIRECT_ANSWER)
    unknown = replace(unknown, task_id="unknown")
    with pytest.raises(ValueError, match="unknown task id"):
        evaluate([case], [unknown])
