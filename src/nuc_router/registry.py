"""A deterministic in-memory registry of local tool handlers."""

from typing import Callable, Dict, List

from .schemas import ToolProfile, ToolResult
from .tools import (
    calculator,
    document_search,
    exchange_rate,
    knowledge_search,
    order_lookup,
    weather_lookup,
)


Handler = Callable[[Dict[str, object]], Dict[str, object]]


class ToolRegistry:
    def __init__(self) -> None:
        self._profiles: Dict[str, ToolProfile] = {}
        self._handlers: Dict[str, Handler] = {}

    def register(self, profile: ToolProfile, handler: Handler) -> None:
        if profile.name in self._profiles:
            raise ValueError("tool already registered: {0}".format(profile.name))
        self._profiles[profile.name] = profile
        self._handlers[profile.name] = handler

    def profiles(self) -> List[ToolProfile]:
        return list(self._profiles.values())

    def execute(self, name: str, arguments: Dict[str, object]) -> ToolResult:
        handler = self._handlers.get(name)
        if handler is None:
            return ToolResult(ok=False, error_code="tool_not_found")
        if not isinstance(arguments, dict):
            return ToolResult(ok=False, error_code="invalid_arguments")
        try:
            return ToolResult(ok=True, output=handler(arguments))
        except (TypeError, ValueError, ZeroDivisionError) as error:
            return ToolResult(
                ok=False, error_code="invalid_arguments", error_message=str(error)
            )


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for profile, handler in _DEFAULT_TOOLS:
        registry.register(profile, handler)
    return registry


def _profile(
    name: str, description: str, parameters: Dict[str, object], risk: str
) -> ToolProfile:
    return ToolProfile(
        name=name,
        server="local-fixtures",
        description=description,
        parameters=parameters,
        schema_tokens=32,
        cost=0.0,
        latency_ms=1,
        risk=risk,
    )


_DEFAULT_TOOLS = (
    (
        _profile(
            "calculator",
            "Evaluate safe numeric arithmetic.",
            {"expression": "string"},
            "low",
        ),
        calculator,
    ),
    (
        _profile(
            "weather_lookup",
            "Look up deterministic weather for a supported city.",
            {"city": "string"},
            "low",
        ),
        weather_lookup,
    ),
    (
        _profile(
            "knowledge_search",
            "Search the local knowledge facts.",
            {"query": "string"},
            "low",
        ),
        knowledge_search,
    ),
    (
        _profile(
            "order_lookup",
            "Look up a deterministic order record.",
            {"order_id": "string"},
            "medium",
        ),
        order_lookup,
    ),
    (
        _profile(
            "exchange_rate",
            "Look up a deterministic exchange pair.",
            {"pair": "string"},
            "low",
        ),
        exchange_rate,
    ),
    (
        _profile(
            "document_search",
            "Search the local short documents.",
            {"query": "string"},
            "low",
        ),
        document_search,
    ),
)
