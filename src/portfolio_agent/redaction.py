from __future__ import annotations

from typing import Any, Dict, Tuple
import hashlib
import json
import re


FINGERPRINT_KEY_PREFIX = "key_sha256_"
SAFE_STRING_LIMIT = 128
MAX_CONTAINER_ITEMS = 32
MAX_NESTING_DEPTH = 8

WHOLE_VALUE_KEYS = {"argv", "workspace", "cwd", "environment", "env", "stdout", "stderr"}
PATH_KEYS = {"path", "paths", "target"}
SAFE_STRING_KEYS = {"event", "kind", "match_type", "status", "type"}
PRIORITY_KEYS = {
    "count",
    "counts",
    "duration_ms",
    "exit_code",
    "name",
    "ok",
    "output",
    "path",
    "paths",
    "result",
    "revision",
    "round",
    "status",
    "tested_revision",
    "timed_out",
    "tool_calls",
    "truncated",
}

KNOWN_KEYS = {
    "_overflow",
    "approved",
    "arguments",
    "argv",
    "bytes",
    "bytes_written",
    "call_id",
    "chars",
    "content",
    "count",
    "counts",
    "cwd",
    "details",
    "duration_ms",
    "elapsed_ms",
    "env",
    "environment",
    "error",
    "event",
    "exit_code",
    "expression",
    "feedback",
    "glob",
    "items",
    "kind",
    "line",
    "line_number",
    "match_count",
    "match_type",
    "matches",
    "max_lines",
    "metadata",
    "name",
    "new",
    "new_text",
    "ok",
    "old",
    "old_text",
    "output",
    "overwritten",
    "patch",
    "path",
    "paths",
    "policy",
    "query",
    "rank",
    "reason",
    "replacements",
    "result",
    "results",
    "revision",
    "round",
    "sha256",
    "snippet",
    "start_line",
    "status",
    "stderr",
    "stdout",
    "summary",
    "target",
    "tested_revision",
    "text",
    "timed_out",
    "tool_calls",
    "truncated",
    "type",
    "workspace",
}


def _fingerprint(value: str) -> Dict[str, Any]:
    return {
        "chars": len(value),
        "sha256": hashlib.sha256(value.encode("utf-8")).hexdigest(),
    }


def _serialized(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _fingerprint_value(value: Any) -> Dict[str, Any]:
    return _fingerprint(value if isinstance(value, str) else _serialized(value))


def _scalar_token(value: Any) -> bytes:
    if value is None:
        return b"none"
    if isinstance(value, bool):
        return b"bool:true" if value else b"bool:false"
    if isinstance(value, (int, float)):
        return "number:{0}".format(repr(value)).encode("utf-8")
    if isinstance(value, str):
        return b"string:" + value.encode("utf-8")
    return "{0}:{1}".format(type(value).__name__, str(value)).encode("utf-8", errors="replace")


def _stable_sha256(value: Any) -> str:
    digest = hashlib.sha256()
    stack = [("value", value)]
    seen = set()
    while stack:
        operation, item = stack.pop()
        if operation == "token":
            digest.update(item)
            continue
        if isinstance(item, dict):
            identity = id(item)
            if identity in seen:
                digest.update(b"dict:reference")
                continue
            seen.add(identity)
            ordered = sorted(item.items(), key=lambda pair: _scalar_token(pair[0]))
            digest.update("dict:{0}:".format(len(item)).encode("ascii"))
            stack.append(("token", b"dict:end"))
            for item_key, item_value in reversed(ordered):
                stack.append(("value", item_value))
                stack.append(("value", item_key))
            continue
        if isinstance(item, (list, tuple)):
            identity = id(item)
            if identity in seen:
                digest.update(b"sequence:reference")
                continue
            seen.add(identity)
            digest.update("sequence:{0}:".format(len(item)).encode("ascii"))
            stack.append(("token", b"sequence:end"))
            for child in reversed(item):
                stack.append(("value", child))
            continue
        token = _scalar_token(item)
        digest.update("scalar:{0}:".format(len(token)).encode("ascii"))
        digest.update(token)
    return digest.hexdigest()


def _container_summary(value: Any) -> Dict[str, Any]:
    return {
        "count": len(value),
        "sha256": _stable_sha256(value),
    }


def _redacted_key(key: Any) -> str:
    if isinstance(key, str) and key in KNOWN_KEYS:
        return key
    digest = hashlib.sha256(_serialized(key).encode("utf-8")).hexdigest()
    return FINGERPRINT_KEY_PREFIX + digest


def _has_unsafe_path_syntax(value: str) -> bool:
    normalized = value.strip().replace("\\", "/")
    if re.search(r"%[0-9A-Fa-f]{2}", normalized):
        return True
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", normalized):
        return True
    if normalized.startswith(("/", "~/")):
        return True
    if re.match(r"^[A-Za-z]:", normalized):
        return True
    return ".." in normalized.split("/")


def _is_safe_relative_path(value: str) -> bool:
    return bool(value) and "\x00" not in value and not _has_unsafe_path_syntax(value)


def _is_tool_name_position(event_type: str, path: Tuple[Any, ...]) -> bool:
    if event_type == "tool_call":
        return path == ("name",)
    return (
        event_type == "model_response"
        and len(path) == 3
        and path[0] == "tool_calls"
        and isinstance(path[1], int)
        and path[2] == "name"
    )


def _redact_dict(value: Dict[Any, Any], event_type: str, path: Tuple[Any, ...]) -> Dict[str, Any]:
    items = list(value.items())
    overflow = len(items) > MAX_CONTAINER_ITEMS
    if overflow:
        priority_items = [item for item in items if isinstance(item[0], str) and item[0] in PRIORITY_KEYS]
        other_items = [
            item
            for item in items
            if not (isinstance(item[0], str) and item[0] in PRIORITY_KEYS)
        ]
        items = (priority_items + other_items)[:MAX_CONTAINER_ITEMS]
    redacted = {
        _redacted_key(item_key): _redact(
            item_value,
            item_key if isinstance(item_key, str) else "",
            event_type,
            path + (item_key,),
        )
        for item_key, item_value in items
    }
    if overflow:
        redacted["_overflow"] = _container_summary(value)
    return redacted


def _redact(value: Any, key: str, event_type: str, path: Tuple[Any, ...]) -> Any:
    if key in WHOLE_VALUE_KEYS:
        if isinstance(value, (dict, list, tuple)):
            return _container_summary(value)
        return _fingerprint_value(value)
    if isinstance(value, (dict, list, tuple)) and len(path) >= MAX_NESTING_DEPTH:
        return _container_summary(value)
    if isinstance(value, dict):
        return _redact_dict(value, event_type, path)
    if isinstance(value, (list, tuple)):
        if len(value) > MAX_CONTAINER_ITEMS:
            return _container_summary(value)
        return [
            _redact(item, key if key in PATH_KEYS else "", event_type, path + (index,))
            for index, item in enumerate(value)
        ]
    if isinstance(value, str):
        if _has_unsafe_path_syntax(value):
            return _fingerprint(value)
        if key in PATH_KEYS and _is_safe_relative_path(value):
            return value
        if key in SAFE_STRING_KEYS and len(value) <= SAFE_STRING_LIMIT:
            return value
        if key == "name" and _is_tool_name_position(event_type, path) and len(value) <= SAFE_STRING_LIMIT:
            return value
        return _fingerprint(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _fingerprint_value(value)


def redact_payload(event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _redact(dict(payload), "", event_type, ())
