from pathlib import Path

from portfolio_agent.tools import build_default_registry


ROOT = Path(__file__).resolve().parents[1]


def read_project_file(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_runner_does_not_import_concrete_provider_clients() -> None:
    source = read_project_file("src/portfolio_agent/runner.py")

    assert "DeepSeekChatClient" not in source
    assert "MockModelClient" not in source


def test_tools_and_model_client_do_not_depend_on_cli_or_each_other() -> None:
    tools_source = read_project_file("src/portfolio_agent/tools.py")
    model_client_source = read_project_file("src/portfolio_agent/model_client.py")

    assert "portfolio_agent.cli" not in tools_source
    assert "from .cli" not in tools_source
    assert "portfolio_agent.tools" not in model_client_source
    assert "from .tools" not in model_client_source


def test_removed_provider_config_does_not_reappear() -> None:
    removed_provider = "op" + "enai"
    checked_files = [
        "README.md",
        "README.zh-CN.md",
        ".env.example",
        "pyproject.toml",
        "setup.py",
    ]

    for path in checked_files:
        assert removed_provider not in read_project_file(path).lower()


def test_write_tools_are_registered_as_write_tools() -> None:
    registry = build_default_registry()
    write_tools = [
        tool.name
        for tool in registry._tools.values()
        if tool.name in {"write_file", "patch_file"} and tool.is_write
    ]

    assert sorted(write_tools) == ["patch_file", "write_file"]
