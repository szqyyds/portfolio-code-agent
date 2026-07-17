from pathlib import Path

import pytest

from portfolio_agent.approval import StaticApprovalPolicy
from portfolio_agent.errors import ToolError
from portfolio_agent.tools import ExecutionContext, build_default_registry


def make_context(tmp_path: Path, *, allow_write: bool = False, approve: bool = True) -> ExecutionContext:
    return ExecutionContext(
        workspace_root=tmp_path,
        allow_write=allow_write,
        approval_policy=StaticApprovalPolicy(approve=approve),
    )


def test_read_file_rejects_path_escape(tmp_path: Path) -> None:
    registry = build_default_registry()

    with pytest.raises(ToolError, match="outside the workspace"):
        registry.execute("read_file", {"path": "../secret.txt"}, make_context(tmp_path))


def test_search_files_finds_content_and_skips_blocked_dirs(tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "agent.txt").write_text("tool calling makes agents useful\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("tool calling hidden\n", encoding="utf-8")
    registry = build_default_registry()

    result = registry.execute("search_files", {"query": "tool calling"}, make_context(tmp_path))

    paths = [match["path"] for match in result["matches"]]
    assert "notes/agent.txt" in paths
    assert ".git/config" not in paths


def test_search_files_returns_ranked_items_with_safe_metadata(tmp_path: Path) -> None:
    target = tmp_path / "notes" / "agent.txt"
    target.parent.mkdir()
    target.write_text("first line\nagent loop evidence\n", encoding="utf-8")
    registry = build_default_registry()

    result = registry.execute("search_files", {"query": "agent loop"}, make_context(tmp_path))

    assert result["matches"][0]["path"] == "notes/agent.txt"
    item = result["items"][0]
    assert item["rank"] == 1
    assert item["score"] == 1.0
    assert item["path"] == "notes/agent.txt"
    assert item["line_number"] == 2
    assert item["snippet"] == "agent loop evidence"
    assert item["match_type"] == "content"
    assert item["metadata"]["extension"] == ".txt"
    assert item["metadata"]["size_bytes"] == target.stat().st_size
    assert "absolute_path" not in item["metadata"]


def test_tool_descriptions_include_selection_guidance() -> None:
    schemas = build_default_registry().tool_schemas(include_write=True)

    for schema in schemas:
        description = schema["description"]
        assert "Use when:" in description
        assert "Do not use when:" in description
        assert "Success:" in description
        assert "Failure:" in description


def test_calculator_evaluates_safe_math_and_rejects_code(tmp_path: Path) -> None:
    registry = build_default_registry()
    context = make_context(tmp_path)

    assert registry.execute("calculator", {"expression": "2 + 3 * 4"}, context)["result"] == 14
    with pytest.raises(ToolError, match="unsupported expression"):
        registry.execute("calculator", {"expression": "__import__('os').system('pwd')"}, context)


def test_write_file_requires_allow_write(tmp_path: Path) -> None:
    registry = build_default_registry()

    with pytest.raises(ToolError, match="disabled"):
        registry.execute("write_file", {"path": "out.txt", "content": "hello"}, make_context(tmp_path))


def test_write_file_requires_approval(tmp_path: Path) -> None:
    registry = build_default_registry()

    with pytest.raises(ToolError, match="rejected"):
        registry.execute(
            "write_file",
            {"path": "out.txt", "content": "hello"},
            make_context(tmp_path, allow_write=True, approve=False),
        )


def test_write_file_creates_text_inside_workspace(tmp_path: Path) -> None:
    registry = build_default_registry()

    result = registry.execute(
        "write_file",
        {"path": "docs/out.txt", "content": "hello"},
        make_context(tmp_path, allow_write=True),
    )

    assert result["path"] == "docs/out.txt"
    assert result["bytes_written"] == 5
    assert (tmp_path / "docs" / "out.txt").read_text(encoding="utf-8") == "hello"


def test_write_file_reports_new_file_as_not_overwritten(tmp_path: Path) -> None:
    registry = build_default_registry()

    result = registry.execute(
        "write_file",
        {"path": "new.txt", "content": "hello", "overwrite": True},
        make_context(tmp_path, allow_write=True),
    )

    assert result["overwritten"] is False


def test_patch_file_requires_allow_write(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("hello old world\n", encoding="utf-8")
    registry = build_default_registry()

    with pytest.raises(ToolError, match="disabled"):
        registry.execute(
            "patch_file",
            {"path": "note.txt", "old_text": "old", "new_text": "new"},
            make_context(tmp_path),
        )


def test_patch_file_requires_approval(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("hello old world\n", encoding="utf-8")
    registry = build_default_registry()

    with pytest.raises(ToolError, match="rejected"):
        registry.execute(
            "patch_file",
            {"path": "note.txt", "old_text": "old", "new_text": "new"},
            make_context(tmp_path, allow_write=True, approve=False),
        )


def test_patch_file_replaces_unique_text_inside_workspace(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("hello old world\n", encoding="utf-8")
    registry = build_default_registry()

    result = registry.execute(
        "patch_file",
        {"path": "note.txt", "old_text": "old", "new_text": "new"},
        make_context(tmp_path, allow_write=True),
    )

    assert result["path"] == "note.txt"
    assert result["replacements"] == 1
    assert (tmp_path / "note.txt").read_text(encoding="utf-8") == "hello new world\n"


def test_patch_file_rejects_ambiguous_match(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("old old\n", encoding="utf-8")
    registry = build_default_registry()

    with pytest.raises(ToolError, match="matched 2 times"):
        registry.execute(
            "patch_file",
            {"path": "note.txt", "old_text": "old", "new_text": "new"},
            make_context(tmp_path, allow_write=True),
        )
