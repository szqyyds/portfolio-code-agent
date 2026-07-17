from portfolio_agent.completion import FixCompletionPolicy
from portfolio_agent.run_state import FixRunState


def test_policy_requires_plan_before_final_answer() -> None:
    decision = FixCompletionPolicy(FixRunState()).evaluate("done")

    assert decision.allow is False
    assert decision.event == "plan_required"


def test_policy_requires_test_after_current_write() -> None:
    state = FixRunState()
    state.approve_paths(["app.py"])
    state.record_write("app.py")

    decision = FixCompletionPolicy(state).evaluate("done")

    assert decision.allow is False
    assert decision.event == "verification_required"


def test_policy_requires_new_test_after_write_following_success() -> None:
    state = FixRunState()
    state.approve_paths(["app.py"])
    state.record_write("app.py")
    state.record_test(0)
    state.record_write("app.py")

    decision = FixCompletionPolicy(state).evaluate("done")

    assert decision.allow is False
    assert decision.event == "verification_required"


def test_policy_reports_failed_tests_for_current_revision() -> None:
    state = FixRunState()
    state.approve_paths(["app.py"])
    state.record_write("app.py")
    state.record_test(1)

    decision = FixCompletionPolicy(state).evaluate("done")

    assert decision.allow is False
    assert decision.event == "tests_failed"


def test_policy_allows_verified_current_revision() -> None:
    state = FixRunState()
    state.approve_paths(["app.py"])
    state.record_write("app.py")
    state.record_test(0)

    assert FixCompletionPolicy(state).evaluate("done").allow is True
