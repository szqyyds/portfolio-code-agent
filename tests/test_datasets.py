import json
from collections import Counter
from pathlib import Path

import pytest

from nuc_router.datasets import load_cases
from nuc_router.schemas import Action


DATASET_PATH = Path("datasets/p1/smoke.jsonl")


def test_smoke_dataset_has_balanced_actions():
    cases = load_cases(DATASET_PATH)
    counts = Counter(case.gold_action for case in cases)

    assert len(cases) == 40
    assert counts == {action: 10 for action in Action}


def test_case_ids_are_unique():
    cases = load_cases(DATASET_PATH)

    assert len({case.id for case in cases}) == len(cases)


def test_tool_cases_cover_catalog_and_include_gold_arguments():
    cases = load_cases(DATASET_PATH)
    tool_cases = [case for case in cases if case.gold_action is Action.TOOL_CALL]

    assert {case.gold_tool for case in tool_cases} == {
        "calculator",
        "weather_lookup",
        "knowledge_search",
        "order_lookup",
        "exchange_rate",
        "document_search",
    }
    assert all(case.gold_arguments for case in tool_cases)


def test_loader_rejects_duplicate_ids(tmp_path):
    path = tmp_path / "duplicate.jsonl"
    payload = {
        "id": "duplicate",
        "query": "Hello",
        "gold_action": "direct_answer",
    }
    path.write_text(
        json.dumps(payload) + "\n" + json.dumps(payload) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate case id"):
        load_cases(path)


def test_loader_rejects_tool_case_without_gold_arguments(tmp_path):
    path = tmp_path / "invalid.jsonl"
    path.write_text(
        json.dumps(
            {
                "id": "bad-tool-case",
                "query": "Calculate 1 + 1",
                "gold_action": "tool_call",
                "gold_tool": "calculator",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="gold_arguments"):
        load_cases(path)
