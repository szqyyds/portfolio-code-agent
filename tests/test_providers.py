import json
from urllib.error import URLError

import pytest

from nuc_router.providers import (
    DeepSeekModelClient,
    MockModelClient,
    ModelConfigurationError,
    ModelRequestError,
)


class FakeResponse:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self._payload


def test_mock_provider_returns_four_action_json():
    reply = MockModelClient().complete("system", "TASK: 北京今天的天气如何？")
    payload = json.loads(reply.text)
    assert payload["action"] == "tool_call"
    assert payload["tool_name"] == "weather_lookup"


@pytest.mark.parametrize(
    ("task", "expected_action"),
    [
        ("请介绍一下你自己", "direct_answer"),
        ("查询订单状态", "request_info"),
        ("预测明年的中奖号码", "cannot_answer"),
    ],
)
def test_mock_provider_covers_remaining_actions(task, expected_action):
    payload = json.loads(MockModelClient().complete("system", "TASK: " + task).text)
    assert payload["action"] == expected_action


def test_deepseek_requires_api_key():
    with pytest.raises(ModelConfigurationError, match="DEEPSEEK_API_KEY"):
        DeepSeekModelClient(api_key="")


def test_deepseek_sends_non_streaming_request_and_parses_usage(monkeypatch):
    observed = {}

    def fake_urlopen(request, timeout):
        observed["request"] = request
        observed["timeout"] = timeout
        return FakeResponse(
            {
                "choices": [{"message": {"content": '{"action":"direct_answer"}'}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            }
        )

    monkeypatch.setattr("nuc_router.providers.urlopen", fake_urlopen)
    client = DeepSeekModelClient(api_key="secret", model="deepseek-test")
    reply = client.complete("system text", "user text")

    request_payload = json.loads(observed["request"].data)
    assert request_payload == {
        "model": "deepseek-test",
        "messages": [
            {"role": "system", "content": "system text"},
            {"role": "user", "content": "user text"},
        ],
        "temperature": 0,
        "stream": False,
    }
    assert "secret" not in observed["request"].data.decode("utf-8")
    assert reply.text == '{"action":"direct_answer"}'
    assert reply.input_tokens == 11
    assert reply.output_tokens == 7


@pytest.mark.parametrize("request_error", [URLError("offline"), TimeoutError("slow")])
def test_deepseek_wraps_transport_errors(monkeypatch, request_error):
    def fail_urlopen(request, timeout):
        raise request_error

    monkeypatch.setattr("nuc_router.providers.urlopen", fail_urlopen)
    client = DeepSeekModelClient(api_key="secret")
    with pytest.raises(ModelRequestError, match="DeepSeek request failed"):
        client.complete("system", "user")


def test_deepseek_wraps_invalid_response_shape(monkeypatch):
    monkeypatch.setattr(
        "nuc_router.providers.urlopen",
        lambda request, timeout: FakeResponse(
            {"choices": [{"message": {"content": "ok"}}], "usage": []}
        ),
    )
    client = DeepSeekModelClient(api_key="secret")
    with pytest.raises(ModelRequestError, match="DeepSeek request failed"):
        client.complete("system", "user")
