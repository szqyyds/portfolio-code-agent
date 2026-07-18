import pytest

from nuc_router.policies import AlwaysCallPolicy, NeverCallPolicy, PromptGatePolicy
from nuc_router.providers import MockModelClient, ModelReply, ModelRequestError
from nuc_router.schemas import Action, ToolProfile


class StubModel:
    provider = "stub-provider"
    model = "stub-model"

    def __init__(self, text, input_tokens=13, output_tokens=5):
        self.reply = ModelReply(text, input_tokens, output_tokens)
        self.calls = []

    def complete(self, system_prompt, user_prompt):
        self.calls.append((system_prompt, user_prompt))
        return self.reply


class FailingModel:
    provider = "failed-provider"
    model = "failed-model"

    def complete(self, system_prompt, user_prompt):
        raise ModelRequestError("offline")


@pytest.fixture
def default_tools():
    return [
        ToolProfile(
            name="weather_lookup",
            server="local",
            description="Look up weather",
            parameters={
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
                "additionalProperties": False,
            },
            schema_tokens=20,
            cost=0.0,
            latency_ms=1,
            risk="low",
        ),
        ToolProfile(
            name="order_lookup",
            server="local",
            description="Look up an order",
            parameters={"type": "object", "properties": {}},
            schema_tokens=10,
            cost=0.0,
            latency_ms=1,
            risk="low",
        ),
    ]


def test_never_call_always_answers_directly(default_tools):
    policy = NeverCallPolicy()
    decision = policy.decide("北京天气", default_tools)
    assert policy.name == "never_call"
    assert (policy.provider, policy.model) == ("builtin", "never-call")
    assert decision.action is Action.DIRECT_ANSWER
    assert decision.exposed_tools == ()
    assert (decision.provider, decision.model) == ("builtin", "never-call")


def test_never_call_accepts_explicit_provider_and_model(default_tools):
    policy = NeverCallPolicy(provider="local", model="fixed-answer")

    decision = policy.decide("hello", default_tools)

    assert (policy.provider, policy.model) == ("local", "fixed-answer")
    assert (decision.provider, decision.model) == ("local", "fixed-answer")


def test_prompt_gate_parses_json_decision_and_preserves_metadata(default_tools):
    model = StubModel('{"action":"request_info","reason":"缺少订单号"}')
    policy = PromptGatePolicy(model)
    decision = policy.decide("查询订单", default_tools)

    assert policy.name == "prompt_gate"
    assert (policy.provider, policy.model) == ("stub-provider", "stub-model")
    assert decision.action is Action.REQUEST_INFO
    assert decision.reason == "缺少订单号"
    assert decision.exposed_tools == ("weather_lookup", "order_lookup")
    assert (decision.provider, decision.model) == ("stub-provider", "stub-model")
    assert (decision.input_tokens, decision.output_tokens) == (13, 5)


def test_prompt_gate_rejects_unknown_tool(default_tools):
    policy = PromptGatePolicy(
        StubModel('{"action":"tool_call","tool_name":"ghost","arguments":{}}')
    )
    decision = policy.decide("test", default_tools)
    assert decision.action is Action.CANNOT_ANSWER
    assert decision.error_code == "tool_hallucination"


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"action":"invented"}',
        '{"action":"tool_call","tool_name":"weather_lookup","arguments":[]}',
        '{"action":"direct_answer","answer":7}',
    ],
)
def test_prompt_gate_degrades_malformed_output_with_metadata(default_tools, text):
    decision = PromptGatePolicy(StubModel(text)).decide("test", default_tools)
    assert decision.action is Action.CANNOT_ANSWER
    assert decision.error_code == "invalid_model_output"
    assert decision.provider == "stub-provider"
    assert decision.model == "stub-model"
    assert decision.input_tokens == 13
    assert decision.output_tokens == 5


def test_prompt_gate_converts_model_request_error_to_decision(default_tools):
    decision = PromptGatePolicy(FailingModel()).decide("test", default_tools)
    assert decision.action is Action.CANNOT_ANSWER
    assert decision.error_code == "model_request_error"
    assert decision.provider == "failed-provider"
    assert decision.model == "failed-model"


def test_prompt_gate_documents_actions_and_compact_tools(default_tools):
    model = StubModel('{"action":"direct_answer","answer":"ok"}')
    decision = PromptGatePolicy(model).decide("hello", default_tools)
    system_prompt, user_prompt = model.calls[0]

    assert decision.answer == "ok"
    assert all(action.value in system_prompt for action in Action)
    assert '"name":"weather_lookup"' in user_prompt
    assert '"description":"Look up weather"' in user_prompt
    assert "hello" in user_prompt


def test_mock_prompt_gate_routes_from_task_not_tool_descriptions(default_tools):
    decision = PromptGatePolicy(MockModelClient()).decide(
        "请介绍一下你自己", default_tools
    )
    assert decision.action is Action.DIRECT_ANSWER


@pytest.mark.parametrize(
    "text",
    [
        '{"action":"direct_answer"}',
        '{"action":"request_info"}',
        '{"action":"cannot_answer"}',
    ],
)
def test_prompt_gate_rejects_actions_missing_required_text(default_tools, text):
    decision = PromptGatePolicy(StubModel(text)).decide("test", default_tools)
    assert decision.action is Action.CANNOT_ANSWER
    assert decision.error_code == "invalid_model_output"


def test_always_call_accepts_only_a_known_tool_call(default_tools):
    model = StubModel(
        '{"action":"tool_call","tool_name":"weather_lookup",'
        '"arguments":{"city":"北京"},"reason":"lookup"}'
    )
    policy = AlwaysCallPolicy(model)
    decision = policy.decide("北京天气", default_tools)

    assert policy.name == "always_call"
    assert (policy.provider, policy.model) == ("stub-provider", "stub-model")
    assert decision.action is Action.TOOL_CALL
    assert decision.tool_name == "weather_lookup"
    assert decision.arguments == {"city": "北京"}
    assert "must choose tool_call" in model.calls[0][0]


def test_always_call_degrades_non_tool_action(default_tools):
    model = StubModel('{"action":"direct_answer","answer":"no tool"}')
    decision = AlwaysCallPolicy(model).decide("hello", default_tools)
    assert decision.action is Action.CANNOT_ANSWER
    assert decision.error_code == "invalid_model_output"
