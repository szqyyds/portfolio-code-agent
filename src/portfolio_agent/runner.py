from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
import json
import time

from .approval import ApprovalPolicy, StaticApprovalPolicy
from .completion import AllowCompletionPolicy, CompletionPolicy
from .errors import AgentError, ToolError
from .limits import RunLimits, RunUsage
from .model_client import ModelClient, ModelRequest, ToolCall
from .tools import ExecutionContext, ToolRegistry
from .trace import TraceLogger


SYSTEM_PROMPT = """You are Portfolio Code Agent, a compact CLI assistant.
You are not Claude, Anthropic Claude, ChatGPT, or a model provider's product.
You are the local Portfolio Code Agent runtime using the configured provider/model.
Use tools when they help answer the user's task. Stay inside the workspace.
Prefer patch_file for targeted edits and write_file for new complete files.
Do not claim that a file was written or changed unless write_file or patch_file returned success.
When tool results are enough, provide a concise final answer."""


@dataclass
class AgentRunResult:
    final_text: str
    rounds: int
    trace_events: List[Dict[str, Any]]


class AgentRunner:
    def __init__(
        self,
        model_client: ModelClient,
        registry: ToolRegistry,
        workspace_root: Path,
        approval_policy: Optional[ApprovalPolicy] = None,
        trace: Optional[TraceLogger] = None,
        allow_write: bool = False,
        max_rounds: int = 6,
        runtime_context: Optional[str] = None,
        limits: Optional[RunLimits] = None,
        execution_context: Optional[ExecutionContext] = None,
        completion_policy: Optional[CompletionPolicy] = None,
        system_prompt: Optional[str] = None,
    ) -> None:
        self.model_client = model_client
        self.registry = registry
        self.workspace_root = workspace_root
        self.approval_policy = approval_policy or StaticApprovalPolicy(approve=False)
        self.trace = trace or TraceLogger(verbose=False)
        self.allow_write = allow_write
        self.max_rounds = max_rounds
        self.runtime_context = runtime_context
        self.limits = limits or RunLimits()
        self.execution_context = execution_context or ExecutionContext(
            workspace_root=workspace_root,
            allow_write=allow_write,
            approval_policy=self.approval_policy,
        )
        self.completion_policy = completion_policy or AllowCompletionPolicy()
        self.system_prompt = system_prompt or SYSTEM_PROMPT

    def run(self, task: str) -> AgentRunResult:
        usage = RunUsage()
        system_content = self.system_prompt
        if self.runtime_context:
            system_content = "{0}\n\nRuntime context:\n{1}".format(self.system_prompt, self.runtime_context)
        input_items: List[Dict[str, Any]] = [
            {"role": "system", "content": system_content},
            {"role": "user", "content": task},
        ]
        previous_response_id: Optional[str] = None
        tools = self.registry.tool_schemas(include_write=self.allow_write)

        for round_number in range(1, self.max_rounds + 1):
            request = ModelRequest(
                input_items=input_items,
                tools=tools,
                previous_response_id=previous_response_id,
            )
            response = self.model_client.respond(request)
            if response.response_id:
                previous_response_id = response.response_id

            self.trace.record(
                "model_response",
                round=round_number,
                text=response.text,
                tool_calls=[_tool_call_event(call) for call in response.tool_calls],
            )

            if response.tool_calls:
                input_items = [
                    self._execute_tool_call(call, round_number, usage)
                    for call in response.tool_calls
                ]
                continue

            final_text = (response.text or "").strip()
            if final_text:
                decision = self.completion_policy.evaluate(final_text)
                if not decision.allow:
                    self.trace.record(decision.event or "completion_blocked", round=round_number)
                    input_items = [
                        {
                            "type": "policy_feedback",
                            "content": decision.feedback or "Continue.",
                        }
                    ]
                    continue
                self.trace.record("final", text=final_text)
                return AgentRunResult(
                    final_text=final_text,
                    rounds=round_number,
                    trace_events=list(self.trace.events),
                )

            input_items = [{"role": "user", "content": "Please provide a final answer."}]

        raise AgentError("Agent reached the maximum round limit ({0})".format(self.max_rounds))

    def _execute_tool_call(self, call: ToolCall, round_number: int, usage: RunUsage) -> Dict[str, Any]:
        self.limits.check_tool_call_allowed(usage)
        usage.record_tool_call()
        context = self.execution_context
        started_at = time.perf_counter()
        try:
            result = self.registry.execute(call.name, call.arguments, context)
            payload = {"ok": True, "result": result}
        except ToolError as exc:
            payload = {"ok": False, "error": str(exc)}
        duration_ms = int((time.perf_counter() - started_at) * 1000)

        self.trace.record(
            "tool_call",
            round=round_number,
            name=call.name,
            arguments=call.arguments,
            duration_ms=duration_ms,
            output=payload,
        )
        output_text = json.dumps(payload, ensure_ascii=True)
        self.limits.check_tool_output_allowed(output_text, usage)
        usage.add_tool_output(output_text)
        return {
            "type": "function_call_output",
            "call_id": call.call_id,
            "output": output_text,
        }


def _tool_call_event(call: ToolCall) -> Dict[str, Any]:
    return {"call_id": call.call_id, "name": call.name, "arguments": call.arguments}
