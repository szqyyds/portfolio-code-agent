import pytest

from portfolio_agent.errors import ToolError
from portfolio_agent.run_state import FixRunState


def test_write_requires_an_approved_plan_and_path() -> None:
    state = FixRunState()

    with pytest.raises(ToolError, match="approved plan"):
        state.require_write_path("src/app.py")

    state.approve_paths(["src/app.py"])
    state.require_write_path("src/app.py")
    with pytest.raises(ToolError, match="approved plan scope"):
        state.require_write_path("src/other.py")


def test_write_invalidates_previous_test_result() -> None:
    state = FixRunState()
    state.approve_paths(["src/app.py"])
    state.record_test(0)
    assert state.verified is True

    state.record_write("src/app.py")

    assert state.write_revision == 1
    assert state.changed is True
    assert state.verified is False


def test_test_pass_verifies_only_current_revision() -> None:
    state = FixRunState()
    state.approve_paths(["src/app.py"])
    state.record_write("src/app.py")
    state.record_test(1)
    assert state.verified is False

    state.record_test(0)
    assert state.last_tested_revision == 1
    assert state.verified is True
