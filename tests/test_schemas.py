import pytest

from nuc_router.schemas import Action, Decision


def test_action_vocabulary_is_stable():
    assert [action.value for action in Action] == [
        "direct_answer",
        "tool_call",
        "request_info",
        "cannot_answer",
    ]


def test_decision_rejects_tool_call_without_tool_name():
    with pytest.raises(ValueError, match="tool_name"):
        Decision(action=Action.TOOL_CALL)


def test_decision_rejects_tool_name_for_non_tool_action():
    with pytest.raises(ValueError, match="tool_name"):
        Decision(action=Action.DIRECT_ANSWER, tool_name="calculator")
