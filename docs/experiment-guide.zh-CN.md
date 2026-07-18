# NUC-Router Lab 实验指南

本指南用于复现 P1 的离线 mock 管线，并为后续 DeepSeek 和分层路由实验保留一致的产物结构。

## 1. 环境

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e ".[dev]"
python3 -m pytest -q
```

运行时仅使用 Python 3.9+ 标准库；`pytest` 是开发依赖。建议额外记录 Git commit、Python 版本、操作系统和机器信息。

## 2. 参考配置

[`experiments/configs/p1_mock.json`](../experiments/configs/p1_mock.json) 记录数据集、policy、provider、model、seed 和输出目录。该 JSON 是可版本化的实验记录，**不是 CLI 输入**；当前 CLI 没有 `--config` 参数，需要使用下面的显式 flags。

## 3. 运行 mock benchmark

```bash
python3 -m nuc_router.cli benchmark \
  --dataset datasets/p1/smoke.jsonl \
  --policy prompt-gate \
  --provider mock \
  --model mock-router-v1 \
  --seed 0 \
  --output-dir experiments/runs/p1-mock
```

输出目录包含：

- `p1-smoke.prompt_gate.mock.mock-router-v1.seed-0.traces.jsonl`：每个 case 一条完整 `RunTrace`。
- `p1-smoke.prompt_gate.mock.mock-router-v1.seed-0.report.json`：配置、路径和汇总指标。

同配置重跑会替换 trace，不会追加重复样本。若要保留多次独立重复，请改变 seed 或输出目录，并记录每次 commit。

## 4. 对比 policy

```bash
python3 -m nuc_router.cli benchmark --dataset datasets/p1/smoke.jsonl --policy always-call --provider mock --seed 0 --output-dir experiments/runs/p1-mock
python3 -m nuc_router.cli benchmark --dataset datasets/p1/smoke.jsonl --policy never-call --provider mock --seed 0 --output-dir experiments/runs/p1-mock
python3 -m nuc_router.cli compare experiments/runs/p1-mock/*.report.json --output experiments/reports/p1-mock-comparison
```

compare 生成 `.csv` 和 `.md`。每个 policy 只能出现一个 report；做多 seed 实验时，应先按 seed 分别比较，再由外部分析脚本统计均值和置信区间。

## 5. 指标解读

| 指标 | 分母/含义 |
| --- | --- |
| action accuracy | 全部样本。 |
| Macro-F1 | 四类动作的等权 F1。 |
| unnecessary call rate | gold 为非工具的样本。 |
| missed call rate | gold 为工具调用的样本。 |
| tool hallucination rate | 尝试工具选择的决策；零尝试返回 `0.0`。 |
| tool selection accuracy | gold 为工具调用的样本。 |
| task success | 全部样本，同时要求 trace 成功、动作正确，工具 case 还要工具正确。 |

mock 的数字只验证管线，不代表真实 LLM 能力。不应将 mock 的零 token/零毫秒解读为真实成本或延迟。

## 6. DeepSeek 实验模板

```bash
export DEEPSEEK_API_KEY="sk-your-key"
python3 -m nuc_router.cli benchmark \
  --dataset datasets/p1/smoke.jsonl \
  --policy prompt-gate \
  --provider deepseek \
  --model deepseek-chat \
  --seed 0 \
  --output-dir experiments/runs/p1-deepseek
```

这会产生真实请求和费用。本仓库没有附带已运行的 DeepSeek 结果。正式报告至少应保留：模型精确名称、运行日期、commit、seed、原始 trace/report、API 错误数、费用与延迟环境。建议多 seed 或多次重复后报告均值与区间，不要只选最好的一次。

## 7. 产物管理与检查

`experiments/runs/` 和 `experiments/reports/` 默认忽略，避免将大量运行产物误提交；`experiments/configs/` 需要纳入版本控制。若某次论文实验需要归档原始数据，建议使用独立 release/artifact store 并保留 checksum。

```bash
python3 -m pytest -q
PYTHONPYCACHEPREFIX=/tmp/nuc-router-pyc python3 -m compileall -q src tests setup.py
git diff --check
```
