from io import StringIO
from pathlib import Path

from portfolio_agent.approval import (
    InteractiveFixApprovalPolicy,
    PlanRequest,
    StaticFixApprovalPolicy,
    TestRequest,
)


def test_static_fix_approval_controls_each_gate() -> None:
    policy = StaticFixApprovalPolicy(plan=True, test=False, dirty_workspace=True)

    assert policy.approve_plan(PlanRequest("fix bug", ["app.py"], "pytest")) is True
    assert policy.approve_test(TestRequest(["python", "-m", "pytest"], Path("."))) is False
    assert policy.approve_dirty_workspace([" M app.py"]) is True


def test_interactive_fix_approval_reads_yes_for_plan() -> None:
    stdout = StringIO()
    policy = InteractiveFixApprovalPolicy(stdin=StringIO("y\n"), stdout=stdout)

    approved = policy.approve_plan(PlanRequest("fix bug", ["app.py"], "pytest"))

    assert approved is True
    assert "app.py" in stdout.getvalue()
