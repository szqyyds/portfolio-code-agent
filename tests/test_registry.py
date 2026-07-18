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
