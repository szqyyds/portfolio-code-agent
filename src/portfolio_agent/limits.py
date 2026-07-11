from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .errors import AgentError


@dataclass(frozen=True)
class RunLimits:
    max_tool_calls: Optional[int] = None
    max_tool_output_chars: Optional[int] = None
    max_total_tool_output_chars: Optional[int] = None
    max_estimated_tokens: Optional[int] = None

    def check_tool_call_allowed(self, usage: "RunUsage") -> None:
        if self.max_tool_calls is not None and usage.tool_calls >= self.max_tool_calls:
            raise AgentError("tool call limit reached ({0})".format(self.max_tool_calls))

    def check_tool_output_allowed(self, output_text: str, usage: "RunUsage") -> None:
        output_chars = len(output_text)
        if self.max_tool_output_chars is not None and output_chars > self.max_tool_output_chars:
            raise AgentError("tool output limit exceeded ({0} chars)".format(self.max_tool_output_chars))
        if (
            self.max_total_tool_output_chars is not None
            and usage.total_tool_output_chars + output_chars > self.max_total_tool_output_chars
        ):
            raise AgentError("total tool output limit exceeded ({0} chars)".format(self.max_total_tool_output_chars))
        if self.max_estimated_tokens is not None:
            projected_tokens = _estimate_tokens(usage.total_tool_output_chars + output_chars)
            if projected_tokens > self.max_estimated_tokens:
                raise AgentError("estimated token limit exceeded ({0})".format(self.max_estimated_tokens))


@dataclass
class RunUsage:
    tool_calls: int = 0
    total_tool_output_chars: int = 0
    estimated_tokens: int = 0

    def record_tool_call(self) -> None:
        self.tool_calls += 1

    def add_tool_output(self, output_text: str) -> None:
        self.total_tool_output_chars += len(output_text)
        self.estimated_tokens = _estimate_tokens(self.total_tool_output_chars)


def _estimate_tokens(char_count: int) -> int:
    return (char_count + 3) // 4
