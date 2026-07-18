"""A single-decision, single-tool execution loop."""

import json
import time
from typing import Dict, Optional

from .policies import DecisionPolicy
from .registry import ToolRegistry
from .schemas import Action, Decision, RunTrace, ToolProfile, ToolResult


class NUCRouterAgent:
    def __init__(self, registry: ToolRegistry, policy: DecisionPolicy) -> None:
        self._registry = registry
        self._policy = policy

    def run(
        self, task_id: str, task: str, *, dataset_id: str = ""
    ) -> RunTrace:
        profiles = self._registry.profiles()
        profiles_by_name = {profile.name: profile for profile in profiles}

        started = time.monotonic()
        decision = self._policy.decide(task, profiles)
        decision_latency_ms = _elapsed_ms(started)

        tool_result = None
        tool_latency_ms = 0
        total_cost = 0.0
        if decision.action is Action.TOOL_CALL:
            tool_started = time.monotonic()
            tool_result = self._registry.execute(
                decision.tool_name or "", decision.arguments
            )
            tool_latency_ms = _elapsed_ms(tool_started)
            selected_profile = profiles_by_name.get(decision.tool_name or "")
            if selected_profile is not None:
                total_cost = selected_profile.cost

        return RunTrace(
            task_id=task_id,
            decision=decision,
            dataset_id=dataset_id,
            task=task,
            tool_result=tool_result,
            final_answer=_final_answer(decision, tool_result),
            success=_succeeded(decision, tool_result),
            policy=self._policy.name,
            provider=decision.provider,
            model=decision.model,
            input_tokens=decision.input_tokens,
            output_tokens=decision.output_tokens,
            schema_tokens=_schema_tokens(decision, profiles_by_name),
            decision_latency_ms=decision_latency_ms,
            tool_latency_ms=tool_latency_ms,
            total_cost=total_cost,
            total_latency_ms=decision_latency_ms + tool_latency_ms,
        )


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


def _schema_tokens(
    decision: Decision, profiles_by_name: Dict[str, ToolProfile]
) -> int:
    return sum(
        profiles_by_name[name].schema_tokens
        for name in decision.exposed_tools
        if name in profiles_by_name
    )


def _succeeded(decision: Decision, result: Optional[ToolResult]) -> bool:
    if decision.action is Action.TOOL_CALL:
        return result is not None and result.ok
    return decision.error_code is None


def _final_answer(decision: Decision, result: Optional[ToolResult]) -> str:
    if decision.action is Action.DIRECT_ANSWER:
        return decision.answer
    if decision.action is Action.REQUEST_INFO:
        return "More information is needed: {0}".format(decision.reason)
    if decision.action is Action.CANNOT_ANSWER:
        return "Unable to answer: {0}".format(decision.reason)
    if result is not None and result.ok:
        return "Tool {0} succeeded: {1}".format(
            decision.tool_name,
            json.dumps(result.output, ensure_ascii=False, sort_keys=True),
        )

    error_code = result.error_code if result is not None else "tool_error"
    error_message = result.error_message if result is not None else ""
    detail = ": {0}".format(error_message) if error_message else ""
    return "Tool {0} failed ({1}){2}".format(
        decision.tool_name, error_code, detail
    )


__all__ = ["NUCRouterAgent"]
