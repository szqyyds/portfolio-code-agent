import pytest

from nuc_router import tools as tool_handlers
from nuc_router.registry import build_default_registry


def test_default_registry_has_six_named_tools():
    assert [profile.name for profile in build_default_registry().profiles()] == [
        "calculator",
        "weather_lookup",
        "knowledge_search",
        "order_lookup",
        "exchange_rate",
        "document_search",
    ]


def test_calculator_executes_safe_arithmetic():
    result = build_default_registry().execute(
        "calculator", {"expression": "(12 + 8) / 4"}
    )

    assert result.ok is True
    assert result.output == {"value": 5.0}


@pytest.mark.parametrize(
    ("city", "expected_city"),
    [
        ("北京", "Beijing"),
        ("上海", "Shanghai"),
        ("深圳", "Shenzhen"),
        ("beijing", "Beijing"),
    ],
)
def test_weather_lookup_accepts_supported_city_aliases(city, expected_city):
    result = build_default_registry().execute(
        "weather_lookup", {"city": city}
    )

    assert result.ok is True
    assert result.output["city"] == expected_city


def test_unknown_tool_returns_structured_failure():
    result = build_default_registry().execute("missing", {})

    assert result.ok is False
    assert result.error_code == "tool_not_found"


def test_calculator_rejects_unsafe_syntax():
    result = build_default_registry().execute(
        "calculator", {"expression": "__import__('os').system('echo unsafe')"}
    )

    assert result.ok is False
    assert result.error_code == "invalid_arguments"


def test_calculator_rejects_exponent_beyond_resource_bound():
    result = build_default_registry().execute(
        "calculator", {"expression": "10**1000000"}
    )

    assert result.error_code == "invalid_arguments"


@pytest.mark.parametrize(
    "expression",
    [
        "1+" * 128 + "1",
        "-" * 32 + "1",
    ],
)
def test_calculator_rejects_overlong_or_deep_expressions(expression):
    result = build_default_registry().execute(
        "calculator", {"expression": expression}
    )

    assert result.error_code == "invalid_arguments"


@pytest.mark.parametrize(
    "expression",
    [
        "1000000000001",
        "10**13",
        "(10**12)**9",
    ],
)
def test_calculator_rejects_numeric_resource_bounds(expression):
    result = build_default_registry().execute(
        "calculator", {"expression": expression}
    )

    assert result.error_code == "invalid_arguments"


def test_calculator_stops_at_first_over_bound_power_result(monkeypatch):
    expression = "((((((10**12)**12)**12)**12)**12)**12)"
    real_pow = tool_handlers.operator.pow
    pow_calls = []

    def bounded_pow(left, right):
        pow_calls.append((left, right))
        if len(pow_calls) > 2:
            raise ValueError("evaluation continued past over-bound result")
        return real_pow(left, right)

    monkeypatch.setattr(tool_handlers.operator, "pow", bounded_pow)

    result = build_default_registry().execute(
        "calculator", {"expression": expression}
    )

    assert result.error_code == "invalid_arguments"
    assert len(pow_calls) == 2
