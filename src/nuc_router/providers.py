"""Model-provider boundary for routing decisions."""

import json
import os
import re
from dataclasses import dataclass
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ModelConfigurationError(ValueError):
    """Raised when a model client is missing required configuration."""


class ModelRequestError(RuntimeError):
    """Raised when a model request or response cannot be completed."""


@dataclass(frozen=True)
class ModelReply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class ModelClient(Protocol):
    provider: str
    model: str

    def complete(self, system_prompt: str, user_prompt: str) -> ModelReply:
        ...


class MockModelClient:
    """Deterministic local provider that can exercise each routing action."""

    provider = "mock"
    model = "mock-router-v1"

    def complete(self, system_prompt: str, user_prompt: str) -> ModelReply:
        del system_prompt
        task_text = _routing_task(user_prompt)
        task = task_text.lower()
        if any(keyword in task for keyword in ("中奖号码", "彩票", "predict the future")):
            payload = {"action": "cannot_answer", "reason": "无法可靠回答该问题"}
        elif "订单" in task and not re.search(r"\b[a-z]{0,3}-?\d{3,}\b", task):
            payload = {"action": "request_info", "reason": "缺少订单号"}
        elif any(keyword in task for keyword in ("天气", "weather")):
            payload = {
                "action": "tool_call",
                "tool_name": "weather_lookup",
                "arguments": {"city": _extract_city(task_text)},
                "reason": "需要查询实时天气",
            }
        elif "订单" in task:
            match = re.search(r"\b([a-z]{0,3}-?\d{3,})\b", task)
            payload = {
                "action": "tool_call",
                "tool_name": "order_lookup",
                "arguments": {"order_id": match.group(1).upper() if match else ""},
                "reason": "需要查询订单状态",
            }
        elif re.search(r"(?:计算|calculate)\s+", task, re.IGNORECASE):
            match = re.search(
                r"(?:计算|calculate)\s+([0-9\s+*/().%-]+)",
                task_text,
                re.IGNORECASE,
            )
            expression = match.group(1).strip().rstrip(".") if match else ""
            payload = {
                "action": "tool_call",
                "tool_name": "calculator",
                "arguments": {"expression": expression},
                "reason": "需要执行算术计算",
            }
        else:
            payload = {"action": "direct_answer", "answer": "这是一个可以直接回答的问题。"}
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return ModelReply(text=text)


class DeepSeekModelClient:
    """Minimal DeepSeek Chat Completions client using the standard library."""

    provider = "deepseek"

    def __init__(
        self,
        api_key=None,
        model: str = "deepseek-chat",
        base_url: str = "https://api.deepseek.com/chat/completions",
        timeout: float = 30.0,
    ) -> None:
        resolved_key = os.environ.get("DEEPSEEK_API_KEY", "") if api_key is None else api_key
        if not isinstance(resolved_key, str) or not resolved_key.strip():
            raise ModelConfigurationError("DEEPSEEK_API_KEY is required")
        self._api_key = resolved_key
        self.model = model
        self._base_url = base_url
        self._timeout = timeout

    def complete(self, system_prompt: str, user_prompt: str) -> ModelReply:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "stream": False,
        }
        request = Request(
            self._base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(response_payload, dict):
                raise TypeError("response must be an object")
            content = response_payload["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("message content must be text")
            usage = response_payload.get("usage", {})
            if not isinstance(usage, dict):
                raise TypeError("usage must be an object")
            return ModelReply(
                text=content,
                input_tokens=_token_count(usage.get("prompt_tokens", 0)),
                output_tokens=_token_count(usage.get("completion_tokens", 0)),
            )
        except (
            HTTPError,
            URLError,
            TimeoutError,
            UnicodeError,
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
        ) as error:
            raise ModelRequestError("DeepSeek request failed") from error


def _extract_city(task: str) -> str:
    for city in ("北京", "上海", "广州", "深圳"):
        if city in task:
            return city
    return "北京"


def _routing_task(user_prompt: str) -> str:
    try:
        payload = json.loads(user_prompt)
    except (json.JSONDecodeError, TypeError):
        return user_prompt
    if isinstance(payload, dict) and isinstance(payload.get("task"), str):
        return payload["task"]
    return user_prompt


def _token_count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


__all__ = [
    "DeepSeekModelClient",
    "MockModelClient",
    "ModelClient",
    "ModelConfigurationError",
    "ModelReply",
    "ModelRequestError",
]
