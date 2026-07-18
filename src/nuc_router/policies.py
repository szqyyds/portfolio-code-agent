"""Four-action routing policies."""

import json
from typing import Protocol, Sequence

from .providers import ModelClient, ModelReply, ModelRequestError
from .schemas import Action, Decision, ToolProfile


_SYSTEM_PROMPT = """Choose exactly one routing action and return one JSON object only.
direct_answer: answer without a tool; include answer.
tool_call: call one supplied tool; include tool_name and object arguments.
request_info: ask for missing information; include reason.
cannot_answer: the request cannot be answered safely or reliably; include reason.
Do not invent tools and do not include fields outside action, reason, answer, tool_name, arguments."""


class DecisionPolicy(Protocol):
    name: str
    provider: str
    model: str

    def decide(self, task: str, tools: Sequence[ToolProfile]) -> Decision:
        ...


class NeverCallPolicy:
    """Baseline policy that never exposes or selects a tool."""

    name = "never_call"

    def __init__(
        self, provider: str = "builtin", model: str = "never-call"
    ) -> None:
        self.provider = provider
        self.model = model

    def decide(self, task: str, tools: Sequence[ToolProfile]) -> Decision:
        del tools
        return Decision(
            action=Action.DIRECT_ANSWER,
            answer=task,
            reason="policy does not allow tool calls",
            exposed_tools=(),
            provider=self.provider,
            model=self.model,
        )


class PromptGatePolicy:
    """Let a model choose among all four routing actions."""

    name = "prompt_gate"

    def __init__(self, model_client: ModelClient) -> None:
        self._model_client = model_client
        self.provider = model_client.provider
        self.model = model_client.model

    def decide(self, task: str, tools: Sequence[ToolProfile]) -> Decision:
        return _decide_with_model(self._model_client, task, tools)


class AlwaysCallPolicy:
    """Ask a model to choose a tool and reject every non-tool action."""

    name = "always_call"

    def __init__(self, model_client: ModelClient) -> None:
        self._model_client = model_client
        self.provider = model_client.provider
        self.model = model_client.model

    def decide(self, task: str, tools: Sequence[ToolProfile]) -> Decision:
        return _decide_with_model(
            self._model_client,
            task,
            tools,
            force_tool_call=True,
        )


def _decide_with_model(
    model_client: ModelClient,
    task: str,
    tools: Sequence[ToolProfile],
    force_tool_call: bool = False,
) -> Decision:
    exposed_tools = tuple(tool.name for tool in tools)
    system_prompt = _SYSTEM_PROMPT
    if force_tool_call:
        system_prompt += "\nFor this policy, you must choose tool_call."
    user_prompt = json.dumps(
        {
            "task": task,
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                }
                for tool in tools
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    try:
        reply = model_client.complete(system_prompt, user_prompt)
    except ModelRequestError:
        return _error_decision(
            "model_request_error", model_client, exposed_tools
        )
    return _parse_decision(
        reply,
        model_client,
        exposed_tools,
        force_tool_call=force_tool_call,
    )


def _parse_decision(
    reply: ModelReply,
    model_client: ModelClient,
    exposed_tools: Sequence[str],
    force_tool_call: bool,
) -> Decision:
    try:
        payload = json.loads(reply.text)
    except (json.JSONDecodeError, TypeError):
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )
    if not isinstance(payload, dict):
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )

    permitted_fields = {"action", "reason", "answer", "tool_name", "arguments"}
    if set(payload) - permitted_fields:
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )
    try:
        action = Action(payload.get("action"))
    except (TypeError, ValueError):
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )

    reason = payload.get("reason", "")
    answer = payload.get("answer", "")
    tool_name = payload.get("tool_name")
    arguments = payload.get("arguments", {})
    if not isinstance(reason, str) or not isinstance(answer, str):
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )
    if action is Action.DIRECT_ANSWER and not answer.strip():
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )
    if action in (Action.REQUEST_INFO, Action.CANNOT_ANSWER) and not reason.strip():
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )
    if not isinstance(arguments, dict):
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )
    if force_tool_call and action is not Action.TOOL_CALL:
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )

    if action is Action.TOOL_CALL:
        if not isinstance(tool_name, str) or not tool_name:
            return _error_decision(
                "invalid_model_output", model_client, exposed_tools, reply
            )
        if tool_name not in exposed_tools:
            return _error_decision(
                "tool_hallucination", model_client, exposed_tools, reply
            )
    elif tool_name is not None or arguments:
        return _error_decision(
            "invalid_model_output", model_client, exposed_tools, reply
        )

    return Decision(
        action=action,
        reason=reason,
        answer=answer,
        tool_name=tool_name,
        arguments=arguments,
        exposed_tools=tuple(exposed_tools),
        provider=model_client.provider,
        model=model_client.model,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
    )


def _error_decision(
    error_code: str,
    model_client: ModelClient,
    exposed_tools: Sequence[str],
    reply: ModelReply = None,
) -> Decision:
    return Decision(
        action=Action.CANNOT_ANSWER,
        reason="model did not return a usable routing decision",
        exposed_tools=tuple(exposed_tools),
        error_code=error_code,
        provider=model_client.provider,
        model=model_client.model,
        input_tokens=reply.input_tokens if reply is not None else 0,
        output_tokens=reply.output_tokens if reply is not None else 0,
    )


__all__ = [
    "AlwaysCallPolicy",
    "DecisionPolicy",
    "NeverCallPolicy",
    "PromptGatePolicy",
]
