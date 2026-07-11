from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_legacy_editable_install_has_setup_py_shim() -> None:
    setup_py = ROOT / "setup.py"

    assert setup_py.exists()
    content = setup_py.read_text(encoding="utf-8")
    assert "portfolio-code-agent" in content
    assert "portfolio=portfolio_agent.cli:main" in content
    removed_provider = "op" + "enai"
    assert removed_provider not in content.lower()


def test_project_metadata_and_env_example_do_not_reference_removed_provider() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    removed_provider = "op" + "enai"

    assert removed_provider not in pyproject.lower()
    assert removed_provider not in env_example.lower()


def test_project_uses_portfolio_console_command() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert "portfolio = \"portfolio_agent.cli:main\"" in pyproject
    assert "\nagent = \"portfolio_agent.cli:main\"" not in pyproject
