"""Validated JSONL datasets for reproducible routing benchmarks."""

import json
from pathlib import Path
from typing import Dict, List

from .schemas import Action, TaskCase


def load_cases(path: Path) -> List[TaskCase]:
    cases = []
    seen_ids = set()
    with Path(path).open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
                case = _parse_case(payload)
            except (json.JSONDecodeError, TypeError, ValueError) as error:
                raise ValueError(
                    "invalid dataset case on line {0}: {1}".format(
                        line_number, error
                    )
                ) from error
            if case.id in seen_ids:
                raise ValueError("duplicate case id: {0}".format(case.id))
            seen_ids.add(case.id)
            cases.append(case)
    return cases


def _parse_case(payload: object) -> TaskCase:
    if not isinstance(payload, dict):
        raise ValueError("case must be a JSON object")
    allowed_fields = {
        "id",
        "query",
        "gold_action",
        "gold_tool",
        "gold_arguments",
    }
    if set(payload) - allowed_fields:
        raise ValueError("case contains unknown fields")

    case_id = _required_text(payload, "id")
    query = _required_text(payload, "query")
    try:
        action = Action(payload.get("gold_action"))
    except (TypeError, ValueError) as error:
        raise ValueError("gold_action is invalid") from error

    gold_tool = payload.get("gold_tool")
    gold_arguments = payload.get("gold_arguments", {})
    if not isinstance(gold_arguments, dict):
        raise ValueError("gold_arguments must be an object")
    if action is Action.TOOL_CALL:
        if not isinstance(gold_tool, str) or not gold_tool.strip():
            raise ValueError("gold_tool is required for tool_call")
        if not gold_arguments:
            raise ValueError("gold_arguments is required for tool_call")
    elif gold_tool is not None or gold_arguments:
        raise ValueError("gold tool fields are only valid for tool_call")

    return TaskCase(
        case_id=case_id,
        query=query,
        expected_action=action,
        expected_tool_name=gold_tool,
        gold_arguments=dict(gold_arguments),
    )


def _required_text(payload: Dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{0} must be non-empty text".format(key))
    return value.strip()


__all__ = ["load_cases"]
