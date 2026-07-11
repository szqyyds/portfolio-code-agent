from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
import json
import os
import time

from .approval import StaticApprovalPolicy
from .errors import AgentError
from .limits import RunLimits
from .model_client import DeepSeekChatClient, MockModelClient
from .runner import AgentRunner
from .tools import build_default_registry
from .trace import TraceLogger


@dataclass(frozen=True)
class EvalCase:
    name: str
    task: str
    mock: bool = False
    expect_contains: Optional[str] = None
    expect_tool_calls: Optional[List[str]] = None
    max_rounds: Optional[int] = None


@dataclass
class EvalAttempt:
    name: str
    passed: bool
    final_text: str = ""
    rounds: int = 0
    tool_calls: List[str] = field(default_factory=list)
    error: Optional[str] = None
    latency_ms: int = 0


@dataclass
class EvalSummary:
    total: int
    passed: int
    failed: int
    attempts: List[EvalAttempt]


def load_cases(path: Path) -> List[EvalCase]:
    cases: List[EvalCase] = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError("{0}:{1}: invalid JSON: {2}".format(path, line_number, exc))
        if not isinstance(data, dict):
            raise ValueError("{0}:{1}: eval case must be an object".format(path, line_number))
        task = data.get("task")
        if not isinstance(task, str) or not task:
            raise ValueError("{0}:{1}: task must be a non-empty string".format(path, line_number))
        name = data.get("name") if isinstance(data.get("name"), str) else "case_{0}".format(line_number)
        expect_tool_calls = data.get("expect_tool_calls")
        if expect_tool_calls is not None and not (
            isinstance(expect_tool_calls, list) and all(isinstance(item, str) for item in expect_tool_calls)
        ):
            raise ValueError("{0}:{1}: expect_tool_calls must be a list of strings".format(path, line_number))
        expect_contains = data.get("expect_contains")
        if expect_contains is not None and not isinstance(expect_contains, str):
            raise ValueError("{0}:{1}: expect_contains must be a string".format(path, line_number))
        max_rounds = data.get("max_rounds")
        if max_rounds is not None and not isinstance(max_rounds, int):
            raise ValueError("{0}:{1}: max_rounds must be an integer".format(path, line_number))
        cases.append(
            EvalCase(
                name=name,
                task=task,
                mock=bool(data.get("mock", False)),
                expect_contains=expect_contains,
                expect_tool_calls=expect_tool_calls,
                max_rounds=max_rounds,
            )
        )
    return cases


def run_eval(
    cases: List[EvalCase],
    *,
    workspace: Path,
    provider: str,
    model: str,
    allow_write: bool,
    max_rounds: int,
    limits: Optional[RunLimits] = None,
    trace_file: Optional[Path] = None,
) -> EvalSummary:
    attempts = [
        _run_case(
            case,
            workspace=workspace,
            provider=("mock" if case.mock else provider),
            model=("mock" if case.mock else model),
            allow_write=allow_write,
            max_rounds=case.max_rounds or max_rounds,
            limits=limits or RunLimits(),
            trace_file=trace_file,
        )
        for case in cases
    ]
    passed = sum(1 for attempt in attempts if attempt.passed)
    return EvalSummary(total=len(attempts), passed=passed, failed=len(attempts) - passed, attempts=attempts)


def _run_case(
    case: EvalCase,
    *,
    workspace: Path,
    provider: str,
    model: str,
    allow_write: bool,
    max_rounds: int,
    limits: RunLimits,
    trace_file: Optional[Path],
) -> EvalAttempt:
    started_at = time.perf_counter()
    trace = TraceLogger(
        verbose=False,
        trace_file=trace_file,
        context={"provider": provider, "model": model, "case": case.name},
    )
    runner = AgentRunner(
        model_client=_build_model_client(provider, model),
        registry=build_default_registry(),
        workspace_root=workspace,
        approval_policy=StaticApprovalPolicy(approve=False),
        trace=trace,
        allow_write=allow_write,
        max_rounds=max_rounds,
        runtime_context="provider: {0}\nmodel: {1}".format(provider, model),
        limits=limits,
    )
    try:
        result = runner.run(case.task)
    except AgentError as exc:
        return EvalAttempt(
            name=case.name,
            passed=False,
            error=str(exc),
            latency_ms=int((time.perf_counter() - started_at) * 1000),
        )

    tool_calls = [event["name"] for event in result.trace_events if event.get("type") == "tool_call"]
    errors: List[str] = []
    if case.expect_contains and case.expect_contains not in result.final_text:
        errors.append("expected final text to contain: {0}".format(case.expect_contains))
    if case.expect_tool_calls is not None and tool_calls != case.expect_tool_calls:
        errors.append("expected tool calls {0}, got {1}".format(case.expect_tool_calls, tool_calls))

    return EvalAttempt(
        name=case.name,
        passed=not errors,
        final_text=result.final_text,
        rounds=result.rounds,
        tool_calls=tool_calls,
        error="; ".join(errors) if errors else None,
        latency_ms=int((time.perf_counter() - started_at) * 1000),
    )


def _build_model_client(provider: str, model: str):
    if provider == "mock":
        return MockModelClient()
    if provider == "deepseek":
        api_key = os.environ.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise AgentError("DEEPSEEK_API_KEY is not set. Export it for DeepSeek runs or use --mock.")
        return DeepSeekChatClient(model=model, api_key=api_key)
    raise AgentError("Unknown provider: {0}".format(provider))
