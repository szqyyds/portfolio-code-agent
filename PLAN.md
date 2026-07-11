# Portfolio Code Agent Plan

## Summary
Build a simple, resume-ready Python CLI agent that demonstrates the core agent loop: model reasoning, tool calls, tool result feedback, trace logging, and safe local file operations.

## Scope
- Python CLI command: `agent "task"`.
- DeepSeek Chat Completions backend for real runs.
- Deterministic mock backend for offline demos and tests.
- Workspace-safe tools: `read_file`, `search_files`, `calculator`, and gated `write_file`.
- Human approval before any file write.
- Interactive mode when `agent` is launched without a task.
- Tests for tools, runner, and CLI behavior.

## Out Of Scope
- Shell execution.
- Web UI.
- Multi-agent orchestration.
- Autonomous code patching.
- Persistent memory.

## Implementation Steps
1. Create package skeleton, CLI, docs, and configuration.
2. Implement tool registry and safe local tools.
3. Implement model client abstraction with DeepSeek and mock backends.
4. Implement the agent runner loop, provider routing, REPL commands, and trace logger.
5. Add README demo commands and run the test suite.

## Acceptance Criteria
- `python3 -m pytest tests` passes.
- `python3 -m portfolio_agent.cli --mock "say hello"` prints a mock answer.
- `python3 -m portfolio_agent.cli --mock --verbose "read README.md"` shows a tool trace.
- `python3 -m portfolio_agent.cli --provider deepseek "read README.md"` uses `DEEPSEEK_API_KEY`.
- `python3 -m portfolio_agent.cli` enters interactive mode.
- Real DeepSeek runs fail fast with a clear `DEEPSEEK_API_KEY` message when no key is configured.
