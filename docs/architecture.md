# NUC-Router Lab architecture

NUC-Router Lab separates the decision to use a tool from tool execution and evaluation. The central artifact is a single immutable `Decision`: one of four actions, optional tool arguments, exposed-tool names, provider/model identity, token counts, and any routing error.

## Runtime data flow

```mermaid
sequenceDiagram
    participant U as User / TaskCase
    participant C as CLI or Benchmark
    participant A as NUCRouterAgent
    participant P as DecisionPolicy
    participant M as ModelClient
    participant R as ToolRegistry
    participant T as RunTrace

    U->>C: task text
    C->>A: run(task_id, task, dataset_id)
    A->>R: profiles()
    A->>P: decide(task, profiles)
    P->>M: complete(system prompt, compact tools)
    M-->>P: JSON ModelReply
    P-->>A: validated four-action Decision
    opt action == tool_call
        A->>R: execute(tool_name, arguments)
        R-->>A: ToolResult
    end
    A-->>T: decision + result + timing + metadata
    T-->>C: immutable RunTrace
```

`PromptGatePolicy` permits all four actions. `AlwaysCallPolicy` uses the same model boundary but rejects a non-tool response. `NeverCallPolicy` is a model-free baseline that returns `direct_answer`. A hallucinated tool is converted into a structured `cannot_answer` decision with `error_code="tool_hallucination"`; the unregistered tool never reaches execution.

## Components and responsibilities

| Module | Responsibility |
| --- | --- |
| `schemas.py` | Immutable actions, decisions, cases, tool profiles/results, and traces. |
| `providers.py` | `ModelClient` protocol, deterministic mock, and minimal DeepSeek HTTP adapter. |
| `policies.py` | Prompts, JSON validation, four-action policy variants, authoritative provider/model metadata. |
| `registry.py` | Deterministic tool registration, profile listing, dispatch, and normalized errors. |
| `tools.py` | Six pure fixture handlers, including restricted arithmetic evaluation. |
| `agent.py` | Exactly one routing decision, optional one-tool execution, success and latency attribution. |
| `trace.py` | Stable JSONL serialization, append, load, and validation. |
| `datasets.py` | JSONL case loading and gold-data validation. |
| `metrics.py` | Alignment by case ID and objective aggregate metrics. |
| `benchmark.py` | Seeded runs, artifacts, report comparison, and stable CSV/Markdown output. |
| `cli.py` | `ask`, `demo`, `benchmark`, and `compare` user interfaces. |

These boundaries intentionally avoid an agent framework. Each protocol and data object can be tested directly, and the dependency flow stays one-way: provider and tool adapters do not know about the CLI or benchmark.

## Metadata and reproducibility

Provider/model labels originate at `ModelClient`, are exposed by `DecisionPolicy`, copied into `Decision`, and then attributed by `NUCRouterAgent` to `RunTrace`. `BenchmarkConfig` retains the same labels for deterministic run IDs and reports, but validation rejects a mismatch with the policy. The benchmark does not rewrite trace metadata; this prevents a configuration label from disguising the client that actually produced a decision.

A run ID includes dataset ID, policy, provider, model, seed, and optional limit. Case order uses a local seeded `random.Random`. Repeating the same configuration replaces its trace file instead of appending duplicate samples. Evaluation requires one and only one trace for every selected case.

## Metrics semantics

- Action accuracy and four-class Macro-F1 cover `direct_answer`, `tool_call`, `request_info`, and `cannot_answer`.
- Unnecessary-call rate is conditioned on gold non-tool cases.
- Missed-call and tool-selection accuracy are conditioned on gold tool cases.
- Tool-hallucination rate is conditioned on attempted tool selections: `tool_call` decisions or `tool_hallucination` errors. Zero attempts yields `0.0`.
- Task success requires a successful trace, the gold action, and—for tool cases—the gold tool.
- Schema exposure, model input/output tokens, decision latency, tool latency, and total latency are averaged over all aligned samples.

The mock client reports zero model tokens. Local operations can complete below the integer-millisecond clock resolution. Those zeros describe the adapter and measurement resolution, not a free or zero-latency live model.

## Benchmark artifacts

```mermaid
flowchart TD
    CASES["JSONL TaskCase dataset"] --> ORDER["seeded order + optional limit"]
    ORDER --> RUNS["NUCRouterAgent runs"]
    RUNS --> JSONL["run_id.traces.jsonl"]
    RUNS --> EVAL["MetricsReport"]
    EVAL --> JSON["run_id.report.json"]
    JSON --> COMPARE["compare_reports"]
    COMPARE --> CSV["comparison.csv"]
    COMPARE --> MD["comparison.md"]
```

`experiments/configs/p1_mock.json` records a reference parameter set for humans and external automation. It is not consumed by the CLI; the supported interface uses explicit flags so documented commands match executable behavior.

## Trust boundary and limitations

The mock tools are local deterministic fixtures. The DeepSeek adapter sends the policy prompt and tool descriptions to a remote API and trusts the response only after strict JSON/action/field validation. It catches transport and response-shape failures and converts them to model request errors, but it does not implement retries, streaming, rate-limit coordination, or provider observability.

This MVP is not a sandbox. Registering a new handler gives that Python function the process's permissions. Production use needs constrained execution, authentication, secret management, timeouts, rate limits, provider retries, stronger schema validation, and monitoring. The 40-case dataset is an integration benchmark, not proof of generalization.
