from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional
import ast
import operator
import os
import stat
import tempfile

from .approval import ApprovalPolicy, WriteRequest
from .errors import ToolError


MAX_READ_BYTES = 120_000
MAX_WRITE_BYTES = 200_000
MAX_SEARCH_MATCHES = 20
BLOCKED_PARTS = {
    ".git",
    ".hg",
    ".svn",
    ".env",
    ".venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    ".mypy_cache",
}


@dataclass
class ExecutionContext:
    workspace_root: Path
    allow_write: bool
    approval_policy: ApprovalPolicy
    write_guard: Optional[Callable[[Path], None]] = None
    write_observer: Optional[Callable[[Path], None]] = None


@dataclass
class Tool:
    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[[Dict[str, Any], ExecutionContext], Dict[str, Any]]
    is_write: bool = False

    def schema(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "strict": True,
        }


class ToolRegistry:
    def __init__(self, tools: Iterable[Tool]) -> None:
        self._tools = {tool.name: tool for tool in tools}

    def with_tools(self, tools: Iterable[Tool]) -> "ToolRegistry":
        return ToolRegistry(list(self._tools.values()) + list(tools))

    def tool_schemas(self, include_write: bool = False) -> List[Dict[str, Any]]:
        return [
            tool.schema()
            for tool in self._tools.values()
            if include_write or not tool.is_write
        ]

    def execute(self, name: str, arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        if name not in self._tools:
            raise ToolError("Unknown tool: {0}".format(name))
        if not isinstance(arguments, dict):
            raise ToolError("Tool arguments must be an object")
        return self._tools[name].handler(arguments, context)


def build_default_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            Tool(
                name="read_file",
                description=(
                    "Use when: the task needs the exact contents of one known UTF-8 workspace file. "
                    "Do not use when: the path is unknown; search_files should locate candidates first. "
                    "Success: returns the relative path and full text content within size limits. "
                    "Failure: the file is missing, too large, not UTF-8, hidden, sensitive, or outside the workspace."
                ),
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                    "additionalProperties": False,
                },
                handler=read_file,
            ),
            Tool(
                name="search_files",
                description=(
                    "Use when: the task needs to find files or evidence by filename or text query. "
                    "Do not use when: the user already supplied an exact file path and full content is needed; use read_file. "
                    "Success: returns ranked workspace-safe matches with snippets and public metadata. "
                    "Failure: the query is empty, the glob escapes the workspace, or matching files are unreadable."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "glob": {"type": "string"},
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
                handler=search_files,
            ),
            Tool(
                name="calculator",
                description=(
                    "Use when: the task needs simple arithmetic with numbers and operators. "
                    "Do not use when: the expression contains variables, imports, functions, or code execution. "
                    "Success: returns the numeric result of a safe AST-validated expression. "
                    "Failure: the expression is too long or uses unsupported syntax."
                ),
                parameters={
                    "type": "object",
                    "properties": {"expression": {"type": "string"}},
                    "required": ["expression"],
                    "additionalProperties": False,
                },
                handler=calculator,
            ),
            Tool(
                name="write_file",
                description=(
                    "Use when: a complete new UTF-8 workspace file should be written after user approval. "
                    "Do not use when: only a small existing text block should change; use patch_file instead. "
                    "Success: writes approved content inside the workspace and returns bytes written. "
                    "Failure: writes are disabled, approval is rejected, content is oversized, or the path is unsafe."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                        "overwrite": {"type": "boolean"},
                    },
                    "required": ["path", "content"],
                    "additionalProperties": False,
                },
                handler=write_file,
                is_write=True,
            ),
            Tool(
                name="patch_file",
                description=(
                    "Use when: one exact text block in an existing UTF-8 workspace file should be replaced. "
                    "Do not use when: old_text is uncertain, appears multiple times, or a whole new file is needed. "
                    "Success: replaces exactly one approved match and returns replacement metadata. "
                    "Failure: writes are disabled, approval is rejected, old_text is absent or ambiguous, or the path is unsafe."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "old_text": {"type": "string"},
                        "new_text": {"type": "string"},
                    },
                    "required": ["path", "old_text", "new_text"],
                    "additionalProperties": False,
                },
                handler=patch_file,
                is_write=True,
            ),
        ]
    )


def read_file(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
    path = _safe_path(context.workspace_root, _require_string(arguments, "path"))
    if not path.exists() or not path.is_file():
        raise ToolError("File does not exist: {0}".format(_display_path(context.workspace_root, path)))
    if path.stat().st_size > MAX_READ_BYTES:
        raise ToolError("File is too large to read")
    content = _read_text(path)
    return {"path": _display_path(context.workspace_root, path), "content": content}


def search_files(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
    query = _require_string(arguments, "query")
    if not query.strip():
        raise ToolError("Search query cannot be empty")
    pattern = arguments.get("glob") or "**/*"
    if not isinstance(pattern, str):
        raise ToolError("glob must be a string")
    if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
        raise ToolError("glob must stay inside the workspace")

    matches: List[Dict[str, Any]] = []
    items: List[Dict[str, Any]] = []
    lowered_query = query.lower()
    root = context.workspace_root.resolve()
    for path in root.glob(pattern):
        if len(matches) >= MAX_SEARCH_MATCHES:
            break
        if not path.is_file() or _is_blocked(path, root):
            continue
        relative = _display_path(root, path)
        if lowered_query in relative.lower():
            matches.append({"path": relative, "line_number": None, "line": None, "kind": "filename"})
            items.append(_search_item(rank=len(items) + 1, path=path, root=root, match_type="filename", snippet=relative))
            continue
        if path.stat().st_size > MAX_READ_BYTES:
            continue
        try:
            text = _read_text(path)
        except ToolError:
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            if lowered_query in line.lower():
                matches.append(
                    {
                        "path": relative,
                        "line_number": line_number,
                        "line": line[:240],
                        "kind": "content",
                    }
                )
                items.append(
                    _search_item(
                        rank=len(items) + 1,
                        path=path,
                        root=root,
                        match_type="content",
                        snippet=line[:240],
                        line_number=line_number,
                    )
                )
                break
    return {"query": query, "matches": matches, "items": items}


def calculator(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
    expression = _require_string(arguments, "expression")
    if len(expression) > 120:
        raise ToolError("Expression is too long")
    try:
        tree = ast.parse(expression, mode="eval")
        result = _eval_math(tree.body)
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError("unsupported expression: {0}".format(exc))
    return {"expression": expression, "result": result}


def write_file(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
    if not context.allow_write:
        raise ToolError("write_file is disabled; rerun with --allow-write")
    path = _safe_path(context.workspace_root, _require_string(arguments, "path"))
    content = _require_string(arguments, "content")
    overwrite = bool(arguments.get("overwrite", False))
    if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
        raise ToolError("Content is too large to write")
    existed_before = path.exists()
    if existed_before and not overwrite:
        raise ToolError("File already exists; set overwrite=true and approve the write")
    _reject_hard_linked_target(path)
    if context.write_guard:
        context.write_guard(path)
    request = WriteRequest(path=path, content=content, overwrite=overwrite)
    if not context.approval_policy.approve_write(request):
        raise ToolError("write_file rejected by user")
    _reject_hard_linked_target(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_text_atomically(path, content)
    if context.write_observer:
        context.write_observer(path)
    return {
        "path": _display_path(context.workspace_root, path),
        "bytes_written": len(content.encode("utf-8")),
        "overwritten": existed_before and overwrite,
    }


def patch_file(arguments: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
    if not context.allow_write:
        raise ToolError("patch_file is disabled; rerun with --allow-write")
    path = _safe_path(context.workspace_root, _require_string(arguments, "path"))
    old_text = _require_string(arguments, "old_text")
    new_text = arguments.get("new_text")
    if not isinstance(new_text, str):
        raise ToolError("new_text must be a string")
    if not path.exists() or not path.is_file():
        raise ToolError("File does not exist: {0}".format(_display_path(context.workspace_root, path)))
    if path.stat().st_size > MAX_WRITE_BYTES:
        raise ToolError("File is too large to patch")
    _reject_hard_linked_target(path)

    content = _read_text(path)
    match_count = content.count(old_text)
    if match_count == 0:
        raise ToolError("old_text was not found")
    if match_count != 1:
        raise ToolError("old_text matched {0} times; patch_file requires exactly one match".format(match_count))

    patched = content.replace(old_text, new_text, 1)
    if len(patched.encode("utf-8")) > MAX_WRITE_BYTES:
        raise ToolError("Patched content is too large to write")
    if context.write_guard:
        context.write_guard(path)
    request = WriteRequest(path=path, content=patched, overwrite=True)
    if not context.approval_policy.approve_write(request):
        raise ToolError("patch_file rejected by user")
    _reject_hard_linked_target(path)
    _write_text_atomically(path, patched)
    if context.write_observer:
        context.write_observer(path)
    return {
        "path": _display_path(context.workspace_root, path),
        "replacements": 1,
        "bytes_written": len(patched.encode("utf-8")),
    }


def _require_string(arguments: Dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value:
        raise ToolError("{0} must be a non-empty string".format(key))
    return value


def _reject_hard_linked_target(path: Path) -> None:
    if path.exists() and path.stat().st_nlink > 1:
        raise ToolError("hard-linked files cannot be modified safely")


def _write_text_atomically(path: Path, content: str) -> None:
    descriptor, raw_temporary_path = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=".safepatch-write-",
    )
    temporary_path = Path(raw_temporary_path)
    try:
        if path.exists():
            os.fchmod(descriptor, stat.S_IMODE(path.stat().st_mode))
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temporary_path), str(path))
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass
        raise


def _safe_path(root: Path, user_path: str) -> Path:
    requested = Path(user_path)
    if requested.is_absolute():
        raise ToolError("Path is outside the workspace")
    if "\x00" in user_path:
        raise ToolError("Path contains a null byte")
    for part in requested.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            raise ToolError("Path is outside the workspace")
        if part in BLOCKED_PARTS or part.startswith("."):
            raise ToolError("Path uses a hidden or sensitive directory")
    root = root.resolve()
    resolved = (root / requested).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ToolError("Path is outside the workspace")
    return resolved


def _is_blocked(path: Path, root: Path) -> bool:
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError:
        return True
    for part in relative.parts:
        if part in BLOCKED_PARTS or part.startswith("."):
            return True
    return False


def _display_path(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ToolError("Only UTF-8 text files are supported")


def _search_item(
    rank: int,
    path: Path,
    root: Path,
    match_type: str,
    snippet: str,
    line_number: Optional[int] = None,
) -> Dict[str, Any]:
    stat = path.stat()
    return {
        "rank": rank,
        "score": 1.0,
        "path": _display_path(root, path),
        "line_number": line_number,
        "snippet": snippet,
        "match_type": match_type,
        "metadata": {
            "extension": path.suffix,
            "size_bytes": stat.st_size,
            "modified_time": int(stat.st_mtime),
        },
    }


ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
ALLOWED_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_math(node: ast.AST) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_math(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Num):
        return node.n
    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in ALLOWED_BINOPS:
            raise ToolError("unsupported expression")
        left = _eval_math(node.left)
        right = _eval_math(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 8:
            raise ToolError("unsupported expression: exponent too large")
        return ALLOWED_BINOPS[op_type](left, right)
    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in ALLOWED_UNARYOPS:
            raise ToolError("unsupported expression")
        return ALLOWED_UNARYOPS[op_type](_eval_math(node.operand))
    raise ToolError("unsupported expression")
