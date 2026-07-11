# Portfolio Code Agent Architecture

This project is a compact local CLI agent. It keeps the agent pieces visible so they can be explained in interviews without depending on a large orchestration framework.

## Runtime Flow

```mermaid
flowchart LR
    CLI["CLI / REPL"] --> Runner["AgentRunner"]
    Runner --> Model["ModelClient"]
    Model --> Runner
    Runner --> Registry["ToolRegistry"]
    Registry --> Tools["Workspace Tools"]
    Runner --> Trace["TraceLogger"]
    Tools --> Approval["ApprovalPolicy"]
```

1. The CLI resolves provider, model, workspace, write permission, stream mode, and trace file.
2. `AgentRunner` sends the task and tool schemas to the configured `ModelClient`.
3. The model either returns a final answer or one or more tool calls.
4. `ToolRegistry` validates the tool name and dispatches to the implementation.
5. Tool output is returned to the model as structured JSON.
6. The loop stops on a final answer or when `max_rounds` is reached.

## Core Components

`AgentRunner` owns the observe -> act -> observe loop. It does not know provider-specific API details, only the normalized `ModelRequest` and `ModelResult` objects.

`ModelClient` has two implementations:

- `MockModelClient` for offline demos and deterministic tests.
- `DeepSeekChatClient` for DeepSeek Chat Completions.

`ToolRegistry` keeps schemas and handlers in one place. Read-only tools are always available; write tools are exposed only when the user starts the agent with `--allow-write`.

`TraceLogger` records readable verbose output and optional JSONL events through `--trace-file`. The same events can be used later for trajectory evals, debugging, and audit review.

## Tool Permission Model

The tool layer uses a few explicit guardrails:

- All file paths must stay inside the selected workspace.
- Hidden and sensitive directories such as `.git`, `.env`, `.venv`, and `node_modules` are blocked.
- Read and write size limits avoid accidentally sending or rewriting huge files.
- `write_file` and `patch_file` require both `--allow-write` and human approval.
- `patch_file` requires `old_text` to match exactly once, which avoids ambiguous model edits.

This is intentionally simpler than a production permission system, but it demonstrates the key tiering: read-only by default, write tools opt-in, every write human-approved.

## Streaming And Tracing

`--stream` streams the final answer to stdout for a more natural demo. In v1, tool-calling still runs as a normal non-streaming loop.

`--trace-file runs/demo.jsonl` appends structured events:

- `model_response`
- `tool_call`
- `final`

JSONL is cache-friendly and easy to inspect with command-line tools or load into eval scripts.

## Extension Points

Good next steps are:

- Add retries and timeouts around provider calls.
- Add component and trajectory eval fixtures.
- Add a tiny semantic memory layer backed by local JSON or SQLite.
- Add token accounting and model routing for cheaper tasks.
