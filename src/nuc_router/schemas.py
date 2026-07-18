"""Immutable data types shared by the router and tool registry."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional, Tuple


class Action(str, Enum):
    DIRECT_ANSWER = "direct_answer"
    TOOL_CALL = "tool_call"
    REQUEST_INFO = "request_info"
    CANNOT_ANSWER = "cannot_answer"


@dataclass(frozen=True)
class ToolProfile:
    name: str
    server: str
    description: str
    parameters: Dict[str, object]
    schema_tokens: int
    cost: float
    latency_ms: int
    risk: str


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str = ""
    answer: str = ""
    tool_name: Optional[str] = None
    arguments: Dict[str, object] = field(default_factory=dict)
    exposed_tools: Tuple[str, ...] = ()
    error_code: Optional[str] = None
    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0

    def __post_init__(self) -> None:
        if self.action == Action.TOOL_CALL and not self.tool_name:
            raise ValueError("tool_name is required for tool_call decisions")
        if self.action != Action.TOOL_CALL and self.tool_name is not None:
            raise ValueError("tool_name is only valid for tool_call decisions")


@dataclass(frozen=True)
class TaskCase:
    case_id: str
    query: str
    expected_action: Action
    expected_tool_name: Optional[str] = None
    gold_arguments: Dict[str, object] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.case_id

    @property
    def gold_action(self) -> Action:
        return self.expected_action

    @property
    def gold_tool(self) -> Optional[str]:
        return self.expected_tool_name

    @property
    def gold_tool_name(self) -> Optional[str]:
        return self.expected_tool_name


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    output: Dict[str, object] = field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: str = ""


@dataclass(frozen=True)
class RunTrace:
    task_id: str
    decision: Decision
    dataset_id: str = ""
    task: str = ""
    tool_result: Optional[ToolResult] = None
    final_answer: str = ""
    success: bool = False
    policy: str = ""
    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    schema_tokens: int = 0
    decision_latency_ms: int = 0
    tool_latency_ms: int = 0
    total_cost: float = 0.0
    total_latency_ms: int = 0
