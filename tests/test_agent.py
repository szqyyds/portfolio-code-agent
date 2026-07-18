from nuc_router.agent import NUCRouterAgent
from nuc_router.registry import build_default_registry
from nuc_router.schemas import Action, Decision


class FixedPolicy:
    name = "fixed"

    def __init__(self, decision):
        self.decision = decision
        self.calls = 0

    def decide(self, task, tools):
        self.calls += 1
        return self.decision


def agent_with(action):
    reason = "Please provide the missing order id" if action is Action.REQUEST_INFO else ""
    policy = FixedPolicy(Decision(action=action, reason=reason))
    return NUCRouterAgent(build_default_registry(), policy)


def test_agent_executes_selected_tool():
    policy = FixedPolicy(
        Decision(
            action=Action.TOOL_CALL,
            tool_name="calculator",
            arguments={"expression": "6 * 7"},
            exposed_tools=("calculator",),
        )
    )

    trace = NUCRouterAgent(build_default_registry(), policy).run(
        "case-1", "计算 6*7"
    )

    assert trace.success is True
    assert trace.tool_result.output == {"value": 42}
    assert trace.decision_latency_ms >= 0
    assert policy.calls == 1


def test_agent_does_not_execute_tool_for_request_info():
    trace = agent_with(Action.REQUEST_INFO).run("case-2", "查订单")

    assert trace.tool_result is None
    assert trace.final_answer


def test_agent_records_dataset_and_original_task():
    original_task = "查询订单 ORD-1001"

    trace = agent_with(Action.REQUEST_INFO).run(
        "case-attribution", original_task, dataset_id="p1-smoke"
    )

    assert trace.dataset_id == "p1-smoke"
    assert trace.task == original_task


def test_agent_dataset_id_defaults_to_empty_string():
    trace = agent_with(Action.REQUEST_INFO).run("case-default-dataset", "查订单")

    assert trace.dataset_id == ""


def test_agent_copies_decision_metadata_and_counts_exposed_schemas():
    policy = FixedPolicy(
        Decision(
            action=Action.DIRECT_ANSWER,
            answer="hello",
            exposed_tools=("calculator", "weather_lookup"),
            provider="stub-provider",
            model="stub-model",
            input_tokens=17,
            output_tokens=3,
        )
    )

    trace = NUCRouterAgent(build_default_registry(), policy).run(
        "case-metadata", "hello"
    )

    assert trace.provider == "stub-provider"
    assert trace.model == "stub-model"
    assert trace.policy == "fixed"
    assert (trace.input_tokens, trace.output_tokens) == (17, 3)
    assert trace.schema_tokens == 64
    assert trace.total_latency_ms == (
        trace.decision_latency_ms + trace.tool_latency_ms
    )


def test_agent_returns_direct_policy_answer():
    policy = FixedPolicy(
        Decision(action=Action.DIRECT_ANSWER, answer="A direct response")
    )

    trace = NUCRouterAgent(build_default_registry(), policy).run(
        "case-direct", "hello"
    )

    assert trace.final_answer == "A direct response"
    assert trace.success is True
    assert trace.tool_result is None


def test_agent_explains_abstention():
    policy = FixedPolicy(
        Decision(action=Action.CANNOT_ANSWER, reason="capability unavailable")
    )

    trace = NUCRouterAgent(build_default_registry(), policy).run(
        "case-abstain", "delete a remote account"
    )

    assert "capability unavailable" in trace.final_answer
    assert trace.success is True
    assert trace.tool_result is None


def test_agent_reports_tool_failure():
    policy = FixedPolicy(
        Decision(
            action=Action.TOOL_CALL,
            tool_name="calculator",
            arguments={"expression": "not arithmetic"},
            exposed_tools=("calculator",),
        )
    )

    trace = NUCRouterAgent(build_default_registry(), policy).run(
        "case-failure", "calculate this"
    )

    assert trace.success is False
    assert trace.tool_result.ok is False
    assert trace.tool_result.error_code == "invalid_arguments"
    assert "invalid_arguments" in trace.final_answer
