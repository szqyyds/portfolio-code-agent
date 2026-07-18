"""Objective metrics for four-action routing traces."""

from dataclasses import dataclass
from typing import Dict, Sequence

from .schemas import Action, RunTrace, TaskCase


@dataclass(frozen=True)
class MetricsReport:
    sample_count: int
    action_accuracy: float
    macro_f1: float
    unnecessary_call_rate: float
    missed_call_rate: float
    tool_hallucination_rate: float
    tool_selection_accuracy: float
    task_success_rate: float
    avg_schema_tokens: float
    avg_input_tokens: float
    avg_output_tokens: float
    avg_decision_latency_ms: float
    avg_tool_latency_ms: float
    avg_total_latency_ms: float

    @property
    def avg_exposed_schema_tokens(self) -> float:
        return self.avg_schema_tokens

    @property
    def average_exposed_schema_tokens(self) -> float:
        return self.avg_schema_tokens

    @property
    def average_input_tokens(self) -> float:
        return self.avg_input_tokens

    @property
    def average_output_tokens(self) -> float:
        return self.avg_output_tokens

    @property
    def average_decision_latency_ms(self) -> float:
        return self.avg_decision_latency_ms

    @property
    def average_tool_latency_ms(self) -> float:
        return self.avg_tool_latency_ms

    @property
    def average_total_latency_ms(self) -> float:
        return self.avg_total_latency_ms


def evaluate(
    cases: Sequence[TaskCase], traces: Sequence[RunTrace]
) -> MetricsReport:
    ordered_cases = list(cases)
    trace_by_id = _index_traces(ordered_cases, traces)
    sample_count = len(ordered_cases)
    if sample_count == 0:
        return MetricsReport(0, *([0.0] * 13))

    aligned_traces = [trace_by_id[case.id] for case in ordered_cases]
    action_correct = sum(
        trace.decision.action is case.gold_action
        for case, trace in zip(ordered_cases, aligned_traces)
    )
    gold_tool_cases = [
        (case, trace)
        for case, trace in zip(ordered_cases, aligned_traces)
        if case.gold_action is Action.TOOL_CALL
    ]
    gold_non_tool_cases = [
        (case, trace)
        for case, trace in zip(ordered_cases, aligned_traces)
        if case.gold_action is not Action.TOOL_CALL
    ]
    unnecessary_calls = sum(
        trace.decision.action is Action.TOOL_CALL
        for _, trace in gold_non_tool_cases
    )
    missed_calls = sum(
        trace.decision.action is not Action.TOOL_CALL
        for _, trace in gold_tool_cases
    )
    correct_tools = sum(
        trace.decision.action is Action.TOOL_CALL
        and trace.decision.tool_name == case.gold_tool
        for case, trace in gold_tool_cases
    )
    hallucinations = sum(
        trace.decision.error_code == "tool_hallucination"
        for trace in aligned_traces
    )
    # The rate is conditioned on attempted tool selections, not all samples.
    tool_selection_attempts = sum(
        trace.decision.action is Action.TOOL_CALL
        or trace.decision.error_code == "tool_hallucination"
        for trace in aligned_traces
    )
    task_successes = sum(
        _task_succeeded(case, trace)
        for case, trace in zip(ordered_cases, aligned_traces)
    )

    return MetricsReport(
        sample_count=sample_count,
        action_accuracy=_rate(action_correct, sample_count),
        macro_f1=_macro_f1(ordered_cases, aligned_traces),
        unnecessary_call_rate=_rate(
            unnecessary_calls, len(gold_non_tool_cases)
        ),
        missed_call_rate=_rate(missed_calls, len(gold_tool_cases)),
        tool_hallucination_rate=_rate(
            hallucinations, tool_selection_attempts
        ),
        tool_selection_accuracy=_rate(correct_tools, len(gold_tool_cases)),
        task_success_rate=_rate(task_successes, sample_count),
        avg_schema_tokens=_average(
            [trace.schema_tokens for trace in aligned_traces]
        ),
        avg_input_tokens=_average(
            [trace.input_tokens for trace in aligned_traces]
        ),
        avg_output_tokens=_average(
            [trace.output_tokens for trace in aligned_traces]
        ),
        avg_decision_latency_ms=_average(
            [trace.decision_latency_ms for trace in aligned_traces]
        ),
        avg_tool_latency_ms=_average(
            [trace.tool_latency_ms for trace in aligned_traces]
        ),
        avg_total_latency_ms=_average(
            [trace.total_latency_ms for trace in aligned_traces]
        ),
    )


def _index_traces(
    cases: Sequence[TaskCase], traces: Sequence[RunTrace]
) -> Dict[str, RunTrace]:
    case_ids = [case.id for case in cases]
    case_id_set = set(case_ids)
    if len(case_id_set) != len(case_ids):
        raise ValueError("case ids must be unique")
    trace_by_id = {}
    for trace in traces:
        if trace.task_id not in case_id_set:
            raise ValueError("trace has unknown task id: {0}".format(trace.task_id))
        if trace.task_id in trace_by_id:
            raise ValueError(
                "expected exactly one trace per case: duplicate {0}".format(
                    trace.task_id
                )
            )
        trace_by_id[trace.task_id] = trace
    if len(trace_by_id) != len(case_ids):
        raise ValueError("expected exactly one trace per case")
    return trace_by_id


def _macro_f1(
    cases: Sequence[TaskCase], traces: Sequence[RunTrace]
) -> float:
    scores = []
    for action in Action:
        true_positives = sum(
            case.gold_action is action and trace.decision.action is action
            for case, trace in zip(cases, traces)
        )
        false_positives = sum(
            case.gold_action is not action and trace.decision.action is action
            for case, trace in zip(cases, traces)
        )
        false_negatives = sum(
            case.gold_action is action and trace.decision.action is not action
            for case, trace in zip(cases, traces)
        )
        scores.append(
            _rate(
                2 * true_positives,
                2 * true_positives + false_positives + false_negatives,
            )
        )
    return _average(scores)


def _task_succeeded(case: TaskCase, trace: RunTrace) -> bool:
    if not trace.success or trace.decision.action is not case.gold_action:
        return False
    if case.gold_action is Action.TOOL_CALL:
        return trace.decision.tool_name == case.gold_tool
    return True


def _rate(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def _average(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


__all__ = ["MetricsReport", "evaluate"]
