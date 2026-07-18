# NUC-Router Lab

<p align="right">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">中文</a>
</p>

NUC-Router Lab is a dependency-free Python research platform for deciding whether an LLM agent should answer directly, call a tool, request more information, or refuse—and for measuring those decisions reproducibly.

## 60-second mock quickstart

Python 3.9 or newer is required. The offline mock provider needs no API key or network access.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e ".[dev]"
python3 -m nuc_router.cli ask "计算 6 * 7" --provider mock
```

The final command routes to `calculator` and prints an answer containing `42`. The installed console command is equivalent:

```bash
nuc-router ask "计算 6 * 7" --provider mock
```

For an interactive session, run `nuc-router demo --provider mock`. Use `/status`, `/trace PATH`, and `/exit` inside the demo.

## Four actions before tool execution

Every policy returns exactly one stable action before any tool can run:

| Action | Meaning |
| --- | --- |
| `direct_answer` | Answer without a tool. |
| `tool_call` | Select one exposed tool and provide arguments. |
| `request_info` | Ask for information required to decide or execute safely. |
| `cannot_answer` | Decline when the request cannot be answered reliably. |

The included policies provide a useful experiment axis: `prompt-gate` lets the model choose among all four actions, `always-call` forces tool selection, and `never-call` is a direct-answer baseline.

## Six deterministic tools

The default registry exposes local fixtures so routing and execution can be tested without external services:

| Tool | Purpose |
| --- | --- |
| `calculator` | Evaluate a restricted numeric arithmetic AST. |
| `weather_lookup` | Return fixture weather for supported cities. |
| `knowledge_search` | Search local facts. |
| `order_lookup` | Retrieve a fixture order by ID. |
| `exchange_rate` | Retrieve a fixture currency pair. |
| `document_search` | Search short local documents. |

Tool profiles include descriptions, argument schemas, schema-token estimates, cost, latency, and risk metadata. `ToolRegistry` keeps registration separate from routing policy and tool implementation.

## Real DeepSeek example

Set a real API key only in your environment, then select the `deepseek` provider:

```bash
export DEEPSEEK_API_KEY="sk-your-key"
python3 -m nuc_router.cli ask "北京天气怎么样？" \
  --provider deepseek \
  --model deepseek-chat \
  --policy prompt-gate
```

This makes a live provider request and may incur cost. The repository does not publish a completed DeepSeek benchmark; run and record one in your own environment before making live-model performance claims.

## Benchmark and compare

Run the bundled 40-case dataset with an explicit provider and policy:

```bash
python3 -m nuc_router.cli benchmark \
  --dataset datasets/p1/smoke.jsonl \
  --policy prompt-gate \
  --provider mock \
  --seed 0 \
  --output-dir experiments/runs/p1-mock
```

The command writes one JSONL trace and one JSON report. Compare one or more reports with:

```bash
python3 -m nuc_router.cli compare \
  experiments/runs/p1-mock/*.report.json \
  --output experiments/reports/p1-mock-comparison
```

The comparison command writes stable-column CSV and Markdown tables. [`experiments/configs/p1_mock.json`](experiments/configs/p1_mock.json) is a human-readable record of the flags above; the CLI intentionally has no `--config` option.

### Example metrics — mock output, not a live-model result

The following values come from the deterministic `mock-router-v1` heuristic on `datasets/p1/smoke.jsonl` with seed `0`. They validate the pipeline; they do **not** estimate DeepSeek quality.

| provider/model | samples | action accuracy | Macro-F1 | unnecessary calls | missed calls | tool hallucination | tool selection accuracy | task success |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mock/mock-router-v1` | 40 | 0.350 | 0.234 | 0.100 | 0.600 | 0.000 | 0.400 | 0.300 |

`tool_hallucination_rate` is conditioned on attempted tool selections. Token and latency fields are also recorded; the mock provider reports zero model tokens and these tiny local runs may round millisecond latency to zero.

## Architecture

```mermaid
flowchart LR
    CLI["CLI: ask / demo / benchmark / compare"] --> POLICY["DecisionPolicy"]
    POLICY --> CLIENT["Mock or DeepSeek ModelClient"]
    POLICY --> DECISION["Four-action Decision"]
    DECISION --> AGENT["NUCRouterAgent"]
    REGISTRY["ToolRegistry: six profiles + handlers"] --> AGENT
    AGENT --> TRACE["RunTrace / JSONL"]
    DATASET["JSONL TaskCase dataset"] --> BENCH["Benchmark runner"]
    AGENT --> BENCH
    BENCH --> METRICS["MetricsReport"]
    METRICS --> REPORTS["JSON / CSV / Markdown"]
```

Provider/model metadata originates at the policy and decision boundary. Benchmark configuration must match that metadata; it cannot relabel traces after execution. See [the architecture guide](docs/architecture.md) for component and data-flow details.

## Repository layout

```text
datasets/p1/                 40-case four-action benchmark
docs/                        architecture, experiment, and interview guides
experiments/configs/         versioned experiment parameter records
src/nuc_router/              policies, providers, agent, tools, traces, metrics, CLI
tests/                       NUC-Router unit, integration, CLI, and packaging tests
pyproject.toml / setup.py    modern packaging plus legacy editable-install shim
```

## Limitations

- The six bundled tools use deterministic fixtures, not production APIs.
- `MockModelClient` is a routing heuristic for offline tests, not an LLM simulator or quality baseline.
- Tool execution is synchronous and single-step; there is no multi-tool planner or concurrent scheduler.
- The benchmark has 40 curated cases and is not statistically representative of open-domain traffic.
- Latency uses local wall-clock measurements; cross-machine comparisons need a controlled environment.
- The DeepSeek adapter has a minimal standard-library HTTP boundary. It has no streaming, retry policy, rate-limit coordinator, or secret manager.
- This research prototype does not sandbox tools or defend against all prompt-injection and provider-output risks.

## Thesis roadmap

1. Expand the dataset with ambiguity, adversarial tool names, cost/risk labels, and independently reviewed gold annotations.
2. Add necessity classifiers and hierarchical routing before full schema exposure.
3. Compare prompt gating, compact classifiers, and learned routers across accuracy, hallucination, token cost, and latency.
4. Introduce multi-step and multi-tool trajectories while preserving decision-level attribution.
5. Run repeated live-provider experiments with confidence intervals, ablations, and versioned raw artifacts.

## Documentation and verification

- [Architecture](docs/architecture.md)
- [Experiment guide (Chinese)](docs/experiment-guide.zh-CN.md)
- [Interview guide (Chinese)](docs/interview-guide.zh-CN.md)

```bash
python3 -m pytest -q
PYTHONPYCACHEPREFIX=/tmp/nuc-router-pyc python3 -m compileall -q src tests setup.py
```
