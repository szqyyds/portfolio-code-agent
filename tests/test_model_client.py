import pytest

from portfolio_agent.errors import ModelError, TransientModelError
from portfolio_agent.model_client import DeepSeekChatClient, MockModelClient, ModelRequest
from portfolio_agent.tools import build_default_registry


class FakeDeepSeekTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, url, headers, payload, timeout):
        self.requests.append(
            {
                "url": url,
                "headers": headers,
                "payload": payload,
                "timeout": timeout,
            }
        )
        return self.responses.pop(0)


def make_tool_call_response():
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "function": {
                                "name": "read_file",
                                "arguments": '{"path":"README.md"}',
                            },
                        }
                    ],
                }
            }
        ]
    }


def make_final_response():
    return {"choices": [{"message": {"content": "Read complete", "tool_calls": None}}]}


class RetryTransport:
    def __init__(self):
        self.calls = 0

    def __call__(self, url, headers, payload, timeout):
        self.calls += 1
        if self.calls == 1:
            raise TransientModelError("temporary network failure")
        return make_final_response()


def test_deepseek_client_retries_transient_failure_once() -> None:
    transport = RetryTransport()
    sleeps = []
    client = DeepSeekChatClient(
        model="deepseek-v4-flash",
        api_key="test-key",
        transport=transport,
        max_retries=2,
        sleep_fn=sleeps.append,
    )

    result = client.respond(ModelRequest(input_items=[{"role": "user", "content": "hi"}], tools=[]))

    assert result.text == "Read complete"
    assert transport.calls == 2
    assert sleeps == [0.25]


def test_deepseek_client_does_not_retry_permanent_failure() -> None:
    def fail(url, headers, payload, timeout):
        raise ModelError("invalid request")

    client = DeepSeekChatClient(
        model="deepseek-v4-flash",
        api_key="test-key",
        transport=fail,
        sleep_fn=lambda _: None,
    )

    with pytest.raises(ModelError, match="invalid request"):
        client.respond(ModelRequest(input_items=[{"role": "user", "content": "hi"}], tools=[]))


def test_deepseek_client_uses_chat_completions_tool_schema() -> None:
    fake_transport = FakeDeepSeekTransport([make_tool_call_response()])
    registry = build_default_registry()
    client = DeepSeekChatClient(model="deepseek-v4-flash", api_key="test-key", transport=fake_transport)

    result = client.respond(
        ModelRequest(
            input_items=[
                {"role": "system", "content": "system"},
                {"role": "user", "content": "read README.md"},
            ],
            tools=registry.tool_schemas(include_write=False),
        )
    )

    request = fake_transport.requests[0]
    payload = request["payload"]
    assert request["url"] == "https://api.deepseek.com/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert payload["model"] == "deepseek-v4-flash"
    assert payload["tools"][0]["type"] == "function"
    assert "function" in payload["tools"][0]
    assert payload["tools"][0]["function"]["name"] == "read_file"
    assert result.tool_calls[0].name == "read_file"
    assert result.tool_calls[0].arguments == {"path": "README.md"}


def test_deepseek_client_returns_tool_output_to_chat_history() -> None:
    fake_transport = FakeDeepSeekTransport([make_tool_call_response(), make_final_response()])
    registry = build_default_registry()
    client = DeepSeekChatClient(model="deepseek-v4-flash", api_key="test-key", transport=fake_transport)
    first = client.respond(
        ModelRequest(
            input_items=[
                {"role": "system", "content": "system"},
                {"role": "user", "content": "read README.md"},
            ],
            tools=registry.tool_schemas(include_write=False),
        )
    )

    second = client.respond(
        ModelRequest(
            input_items=[
                {
                    "type": "function_call_output",
                    "call_id": first.tool_calls[0].call_id,
                    "output": '{"ok": true}',
                }
            ],
            tools=registry.tool_schemas(include_write=False),
        )
    )

    messages = fake_transport.requests[1]["payload"]["messages"]
    assert messages[-1] == {"role": "tool", "tool_call_id": "call_1", "content": '{"ok": true}'}
    assert second.text == "Read complete"


def test_deepseek_client_maps_policy_feedback_without_resetting_history() -> None:
    fake_transport = FakeDeepSeekTransport([make_final_response(), make_final_response()])
    client = DeepSeekChatClient(model="deepseek-v4-flash", api_key="test-key", transport=fake_transport)
    client.respond(ModelRequest(input_items=[{"role": "system", "content": "system"}], tools=[]))

    client.respond(
        ModelRequest(
            input_items=[{"type": "policy_feedback", "content": "run tests first"}],
            tools=[],
        )
    )

    messages = fake_transport.requests[1]["payload"]["messages"]
    assert messages == [
        {"role": "system", "content": "system"},
        {"role": "assistant", "content": "Read complete"},
        {"role": "user", "content": "run tests first"},
    ]


def test_mock_client_uses_policy_feedback_as_current_task() -> None:
    client = MockModelClient()

    result = client.respond(
        ModelRequest(
            input_items=[{"type": "policy_feedback", "content": "run tests first"}],
            tools=[],
        )
    )

    assert result.text == "Mock answer: run tests first"
