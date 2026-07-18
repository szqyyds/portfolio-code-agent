# NUC-Router Lab

<p align="right">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">中文</a>
</p>

NUC-Router Lab 是一个零运行时依赖的 Python 研究平台，用于判断 LLM Agent 应该直接回答、调用工具、请求补充信息还是拒绝回答，并可复现地量化这些决策。

## 60 秒离线快速开始

需要 Python 3.9 或更高版本。mock provider 不需要 API key 和网络。

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e ".[dev]"
python3 -m nuc_router.cli ask "计算 6 * 7" --provider mock
```

最后一条命令会路由到 `calculator`，并输出包含 `42` 的答案。安装后也可直接使用：

```bash
nuc-router ask "计算 6 * 7" --provider mock
```

交互演示使用 `nuc-router demo --provider mock`，会话内支持 `/status`、`/trace PATH` 和 `/exit`。

## 工具执行前的四类动作

| 动作 | 含义 |
| --- | --- |
| `direct_answer` | 不调用工具，直接回答。 |
| `tool_call` | 选择一个已暴露工具并生成参数。 |
| `request_info` | 缺少必要信息时请求补充。 |
| `cannot_answer` | 无法可靠回答时拒绝。 |

三种策略形成可比较的实验轴：`prompt-gate` 由模型在四类动作中选择，`always-call` 强制工具调用，`never-call` 是永不调用工具的基线。

## 六个确定性工具

| 工具 | 用途 |
| --- | --- |
| `calculator` | 计算受限数值算术 AST。 |
| `weather_lookup` | 查询支持城市的固定天气数据。 |
| `knowledge_search` | 检索本地知识事实。 |
| `order_lookup` | 按订单号查询固定订单。 |
| `exchange_rate` | 查询固定汇率对。 |
| `document_search` | 检索本地短文档。 |

工具 profile 包含描述、参数 schema、schema token 估计、成本、延迟与风险元数据。注册、路由策略和具体 handler 保持分离。

## 真实 DeepSeek 调用示例

```bash
export DEEPSEEK_API_KEY="sk-your-key"
python3 -m nuc_router.cli ask "北京天气怎么样？" \
  --provider deepseek \
  --model deepseek-chat \
  --policy prompt-gate
```

该命令会发起真实 provider 请求，可能产生费用。本仓库没有发布已完成的 DeepSeek benchmark；在声称真实模型效果之前，应在自己的环境运行并保存原始结果。

## Benchmark 与对比

```bash
python3 -m nuc_router.cli benchmark \
  --dataset datasets/p1/smoke.jsonl \
  --policy prompt-gate \
  --provider mock \
  --seed 0 \
  --output-dir experiments/runs/p1-mock

python3 -m nuc_router.cli compare \
  experiments/runs/p1-mock/*.report.json \
  --output experiments/reports/p1-mock-comparison
```

benchmark 生成 JSONL trace 和 JSON report；compare 生成稳定列顺序的 CSV 和 Markdown。[`experiments/configs/p1_mock.json`](experiments/configs/p1_mock.json) 只是上述参数的可版本化记录；CLI 当前不支持 `--config`。

### 示例指标：仅为 mock 输出，不是真实模型结果

下表来自确定性 `mock-router-v1` 在 `datasets/p1/smoke.jsonl`、seed `0` 上的运行，用于验证评测管线，不表示 DeepSeek 质量。

| provider/model | 样本数 | 动作准确率 | Macro-F1 | 误调率 | 漏调率 | 工具幻觉率 | 工具选择准确率 | 任务成功率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mock/mock-router-v1` | 40 | 0.350 | 0.234 | 0.100 | 0.600 | 0.000 | 0.400 | 0.300 |

`tool_hallucination_rate` 的分母是尝试工具选择的决策。mock provider 的模型 token 为零，极短本地执行的毫秒延迟也可能取整为零。

## 架构

```mermaid
flowchart LR
    CLI["ask / demo / benchmark / compare"] --> POLICY["四动作 DecisionPolicy"]
    POLICY --> CLIENT["Mock / DeepSeek ModelClient"]
    POLICY --> AGENT["NUCRouterAgent"]
    REGISTRY["ToolRegistry + 6 tools"] --> AGENT
    AGENT --> TRACE["RunTrace / JSONL"]
    DATASET["40-case JSONL"] --> BENCH["Benchmark"]
    AGENT --> BENCH
    BENCH --> METRICS["MetricsReport"]
    METRICS --> REPORT["JSON / CSV / Markdown"]
```

provider/model 元数据来自 policy 和 decision 边界。BenchmarkConfig 必须与 policy 一致，不能在运行后重新标记 trace。详见 [架构文档](docs/architecture.md)。

## 仓库结构

```text
datasets/p1/                 四动作 40-case 数据集
docs/                        架构、实验与面试文档
experiments/configs/         可版本化实验参数记录
src/nuc_router/              policy、provider、agent、tool、trace、metrics、CLI
tests/                       NUC-Router 单元、集成、CLI 和打包测试
pyproject.toml / setup.py    现代打包与旧 pip editable-install shim
```

## 局限

- 六个工具使用固定数据，不是生产 API。
- `MockModelClient` 只是离线路由规则，不是 LLM 模拟器或效果基线。
- 当前仅支持同步、单步工具调用，没有多工具规划与并发调度。
- 40 条人工数据不能代表开放域流量。
- DeepSeek adapter 是最小 HTTP 实现，没有 streaming、retry、rate-limit 协调或 secret manager。
- 当前原型不是工具沙箱，也不能消除 prompt injection 与 provider 输出风险。

## 毕业论文路线

1. 扩充歧义、对抗工具名、成本/风险标签和独立复核的 gold 数据。
2. 在暴露全部 schema 前增加工具必要性分类与分层路由。
3. 比较 prompt gating、小型分类器与学习型 router 在准确率、幻觉、token 成本和延迟上的差异。
4. 扩展到多步/多工具轨迹，同时保留决策级归因。
5. 运行多次真实 provider 实验，报告置信区间、消融和原始产物。

## 文档与验证

- [架构文档](docs/architecture.md)
- [实验指南](docs/experiment-guide.zh-CN.md)
- [面试指南](docs/interview-guide.zh-CN.md)

```bash
python3 -m pytest -q
PYTHONPYCACHEPREFIX=/tmp/nuc-router-pyc python3 -m compileall -q src tests setup.py
```
