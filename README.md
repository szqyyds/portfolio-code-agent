# SafePatch Agent v2

<p align="right">
  <a href="README.md"><img src="https://img.shields.io/badge/lang-English-blue" alt="English"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/lang-中文-red" alt="中文"></a>
</p>

## Project Features

- Hand-written model/tool loop with a max-round stop condition.
- DeepSeek Chat Completions with bounded retry/error handling and an offline mock backend.
- Claude Code style interactive CLI session.
- SafePatch repair workflow with scoped planning, separate approvals, and revision-bound test verification.
- Workspace-safe tools for reading, searching, calculating, writing, and patching files.
- The model can trigger only the user-configured test argv; the runtime separately uses fixed, non-destructive Git snapshot commands.
- Human approval before every write or patch.
- Verbose terminal trace output and JSONL trace files.
- Display-level streaming for final answers.
- Lightweight JSONL eval runner for deterministic agent behavior checks.
- Run limits for tool calls and tool output size.
- Structured search results with ranked snippets and safe metadata.
- Focused tests around tools, runner behavior, CLI behavior, provider parsing, and packaging.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

If your system Python uses an older pip and editable install complains about `setup.py` or build isolation, this project includes a legacy `setup.py` shim. You can either rerun the same command with network access, or use the local build environment directly:

```bash
python3 -m pip install -e ".[dev]" --no-build-isolation
```

For DeepSeek runs:

```bash
export DEEPSEEK_API_KEY=sk-your-deepseek-key-here
export AGENT_PROVIDER=deepseek
export AGENT_MODEL=deepseek-v4-flash
```

No key is needed for mock demos.

## Usage

```bash
portfolio --mock "say hello"
portfolio --mock --verbose "read README.md"
portfolio --mock --stream "say hello"
portfolio --mock --trace-file runs/demo.jsonl "read README.md"
portfolio --mock --max-tool-calls 3 "read README.md"
portfolio eval tests/fixtures/eval/basic.jsonl --mock
portfolio --provider deepseek --verbose "read README.md"
portfolio --mock --allow-write "write a short note"
portfolio "search for AgentRunner in this project"
```

### Verified repair quick start

```bash
portfolio fix \
  --workspace ./target-repo \
  --allow-write \
  --test-command "python -m pytest -q" \
  "修复空列表输入导致的崩溃"
```

SafePatch uses a hand-written agent loop with human-in-the-loop plan approval and per-write approval as separate gates. The model cannot choose or alter the configured test command. `verified` means that exact command passed after the latest successful write; `changed=false, verified=true` means the workspace already passed and is not credited as an agent repair.

Dirty workspaces require confirmation and are never auto-cleaned. Tests execute repository code with the current user's permissions: v2 is not a container sandbox. Trace events are redacted before persistence, but this does not solve prompt injection or local execution risk.

`portfolio eval-fix <cases.jsonl> --provider ... --model ...` runs deterministic fixture materialization against a paid/live provider; it is not part of normal CI. It reports task success, test pass, unsafe-action, and trajectory-cost metrics. It does not create PRs automatically or claim live benchmark results.

By default, the agent can only read and search inside the selected workspace. The `write_file` and `patch_file` tools are only visible when `--allow-write` is passed, and every write asks for confirmation before touching disk.

`--stream` streams the final answer to stdout for demos. Tool calls still execute in the normal non-streaming loop.

`--trace-file` appends structured JSONL events such as model responses, tool calls, and final answers. This is useful for demos, evals, and audit review:

```bash
portfolio --mock --trace-file runs/demo.jsonl "search for AgentRunner"
```

`portfolio eval` runs JSONL golden cases and exits non-zero when any case fails:

```bash
portfolio eval tests/fixtures/eval/basic.jsonl --mock
```

## Interactive Mode

Run `portfolio` with no task to enter an interactive session:

```bash
portfolio
```

Inside the session:

```text
> read README.md
> search for AgentRunner
> /provider deepseek
> /model deepseek-v4-pro
> /verbose on
> /stream on
> /trace runs/session.jsonl
> /write on
> /status
> /exit
```

The interactive shell keeps provider, model, verbose, stream, trace, and write settings between prompts. Each prompt still runs through the same agent loop and safety checks.

## Documentation

- [Architecture overview](docs/architecture.md)
- [Interview guide](docs/interview-guide.zh-CN.md)

## Version Iterations

### v1.0

- Built the first portfolio-ready CLI agent.
- Added DeepSeek and mock model providers.
- Added the core agent loop, tool registry, workspace-safe tools, and human approval policy.
- Added interactive mode, display streaming, JSONL tracing, and focused tests.
- Added architecture documentation for interview review.

### v1.1

- Added ApeRAG-inspired tool descriptions with clearer selection guidance.
- Added structured `search_files` results with ranked snippets and safe metadata.
- Added richer trace events with run IDs, timestamps, elapsed time, and tool duration.
- Added run limits for tool call count and tool output size.
- Added lightweight `portfolio eval` for JSONL golden cases.
- Added architecture boundary tests to protect module responsibilities.

### v2.0 - Current

- Added SafePatch repair workflow: scoped plan approval, per-write approval, revision-bound verification, Git snapshots, and deterministic reports.
- Added trace/redaction, safety rejections, and deterministic component/trajectory eval alongside live-provider `eval-fix`.

## Tests

```bash
python3 -m pytest tests
```
