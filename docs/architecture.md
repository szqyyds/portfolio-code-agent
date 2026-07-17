# SafePatch Agent v2 Architecture

SafePatch Agent is a compact local repair agent whose control flow and safety decisions remain inspectable. The ordinary one-shot CLI and REPL still use the original `AgentRunner`/tool loop; `portfolio fix` adds a repair-specific workflow around that loop.

## v2 Repair Flow

```mermaid
flowchart LR
    CLI["CLI"] --> FIX["portfolio fix"]
    CLI --> DIRECT["one-shot / REPL"]
    FIX --> FW["FixWorkflow"]
    FW --> AR["AgentRunner"]
    DIRECT --> AR
    AR <--> MC["ModelClient"]
    AR --> CT["Restricted coding tools"]
    CT --> FS["FixRunState: approved paths + revision"]
    CT --> PG["Plan / write capability gates"]
    CT --> TG["Configured test argv + test approval"]
    TG --> PR["RestrictedProcessRunner"]
    PR --> FS
    FS --> VB["Revision-bound verification"]
    VB --> RR["FixRunReport"]
    RR --> TR["Redacted trace / deterministic eval"]
```

`FixWorkflow` snapshots Git state, handles dirty-workspace confirmation, assembles scoped coding tools, and turns the final run state into a deterministic report. `AgentRunner` remains the hand-written model/tool loop: it sends normalized requests to a `ModelClient`, executes returned calls through the registry, records trace events, and stops on a permitted final response or the round budget.

## Runtime Gates, Not Prompt Promises

The system prompt tells the model how to collaborate, but prompts are not authorization. Runtime capability gates enforce the relevant boundaries:

- Plan approval scopes exact relative paths before a write is permitted.
- `--allow-write` and per-write approval separately gate `write_file` and `patch_file`.
- The user supplies the test argv; the model can call the configured test tool but cannot choose or alter its command.
- Test execution requires its own approval gate.

`FixRunState` records approved paths and increments a write revision only after a successful content change. A revision is verified only when the configured test command succeeds after that latest revision. This prevents a final text claim from substituting for evidence.

## Safety Boundary And Audit Data

Workspace tools reject paths outside the selected root and block sensitive directories. `patch_file` requires one exact old-text match. Dirty repositories require explicit confirmation and are never auto-cleaned. Git status/diff snapshots and report fields make the final workspace state inspectable.

`TraceLogger` records model, tool, test, and summary events. Trace payloads are redacted before persistence, so JSONL can support debugging, audit review, and deterministic trajectory evaluation without treating raw trace storage as a secret-safe channel.

The test command executes repository code with the current user's permissions. SafePatch v2 is **not** a container sandbox, does not eliminate prompt injection, and does not create pull requests autonomously. The v2.1 direction is isolated worktrees plus containerized or otherwise constrained execution for untrusted repositories.

## Evaluation

`portfolio eval` keeps lightweight component/golden checks. `portfolio eval-fix` materializes versioned Git fixtures, protects initial forbidden-path snapshots (including the CANARY), runs the repair workflow, and reports task success, test pass, unsafe-action, and trajectory-cost metrics. Live-provider evaluation is intentionally separate from normal CI.
