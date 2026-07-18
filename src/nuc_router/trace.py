"""Stable JSONL persistence for NUC-Router run traces."""

import json
import re
from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, List

from .schemas import Action, Decision, RunTrace, ToolResult


TRACE_VERSION = "1.0"
REDACTION_MARKER = "[REDACTED]"
_API_KEY_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]+", re.IGNORECASE
)
_CREDENTIAL_ASSIGNMENT_PATTERN = re.compile(
    r"(?P<prefix>\b(?:client[\s_-]?secret|password|token|secret|"
    r"api[\s_-]?key|authorization)\b"
    r"(?:\s+is\s+|\s*[:=]\s*))"
    r"(?P<value>(?:bearer\s+)?[^\s,;]+)",
    re.IGNORECASE,
)


class JsonlTraceWriter:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    def append(self, trace: RunTrace) -> None:
        payload = _redact(_to_json_value(trace))
        payload = {"trace_version": TRACE_VERSION, **payload}
        with self._path.open("a", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")


def load_traces(path: Path) -> List[RunTrace]:
    traces = []
    with Path(path).open("r", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            payload = json.loads(line)
            if not isinstance(payload, dict):
                raise ValueError("trace line must be a JSON object")
            version = payload.pop("trace_version", None)
            if version != TRACE_VERSION:
                raise ValueError("unsupported trace version: {0}".format(version))
            traces.append(_run_trace_from_dict(payload))
    return traces


def _to_json_value(value):
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {
            field.name: _to_json_value(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, dict):
        return {key: _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_value(item) for item in value]
    return value


def _redact(value):
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            redacted_key = (
                _redact_string(key) if isinstance(key, str) else key
            )
            redacted[redacted_key] = (
                REDACTION_MARKER
                if _is_sensitive_key(key)
                else _redact(item)
            )
        return redacted
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def _redact_string(value: str) -> str:
    value = _CREDENTIAL_ASSIGNMENT_PATTERN.sub(
        lambda match: match.group("prefix") + REDACTION_MARKER,
        value,
    )
    return _API_KEY_PATTERN.sub(REDACTION_MARKER, value)


def _is_sensitive_key(key: object) -> bool:
    if not isinstance(key, str):
        return False
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return (
        "apikey" in normalized
        or "authorization" in normalized
        or "password" in normalized
        or "secret" in normalized
        or normalized == "token"
        or normalized.startswith("token")
        or normalized.endswith("token")
    )


def _run_trace_from_dict(payload: Dict[str, object]) -> RunTrace:
    values = dict(payload)
    decision_payload = values.get("decision")
    if not isinstance(decision_payload, dict):
        raise ValueError("trace decision must be a JSON object")
    values["decision"] = _decision_from_dict(decision_payload)

    result_payload = values.get("tool_result")
    if result_payload is not None:
        if not isinstance(result_payload, dict):
            raise ValueError("trace tool_result must be a JSON object or null")
        values["tool_result"] = ToolResult(**result_payload)
    return RunTrace(**values)


def _decision_from_dict(payload: Dict[str, object]) -> Decision:
    values = dict(payload)
    try:
        values["action"] = Action(values["action"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("trace decision has an invalid action") from error
    exposed_tools = values.get("exposed_tools", [])
    if not isinstance(exposed_tools, list):
        raise ValueError("trace exposed_tools must be a JSON array")
    values["exposed_tools"] = tuple(exposed_tools)
    return Decision(**values)


__all__ = [
    "JsonlTraceWriter",
    "REDACTION_MARKER",
    "TRACE_VERSION",
    "load_traces",
]
