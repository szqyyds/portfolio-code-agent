# NUC-Router Lab 面试指南

## 一句话定位

NUC-Router Lab 把“要不要调工具”从 Agent 的隐式行为变成可记录、可比较、可复现的四分类决策和评测问题。

## 两分钟讲解

这个项目研究 LLM Agent 在工具执行之前的路由决策。我先定义了稳定的四类动作：直接回答、调用工具、请求补充信息和无法回答。`DecisionPolicy` 只负责产生一个结构化 `Decision`，`NUCRouterAgent` 才根据该决策选择性地执行一个工具。这样可以分开分析“是否该调”、“选了哪个”和“工具执行是否成功”。

系统内置 `prompt-gate`、`always-call` 和 `never-call` 三个 policy，也有 mock 与 DeepSeek 两个 provider 边界。默认 registry 注册 calculator、weather、knowledge、order、exchange-rate 和 document-search 六个确定性工具。provider/model 元数据从 client 经 policy、decision 传到 trace；benchmark config 只能校验一致性，不能事后篡改轨迹标签。

评测管线读取 40 条 JSONL case，按 seed 排序，生成每个样本的 JSONL trace 和汇总 JSON report。指标不只是 accuracy，还包括四类 Macro-F1、误调、漏调、工具幻觉、工具选择准确率、任务成功率、schema/token 成本和延迟。compare 再把多个 policy 报告转成稳定的 CSV/Markdown，方便做消融实验。

## 核心设计取舍

| 取舍 | 当前选择 | 理由与代价 |
| --- | --- | --- |
| 四类决策 vs. 二元调用 | 四类 | 区分“信息不足”与“无法可靠回答”，但标注更难。 |
| 手写小内核 vs. Agent 框架 | 手写 | 数据流和指标语义容易审计，但没有现成的 retry/streaming/观测。 |
| 确定性工具 vs. 真实 API | 确定性 fixture | CI 可复现，但不能代表生产网络故障和数据分布。 |
| 单步调用 vs. 多步规划 | 单步 | 便于精确归因路由错误，但覆盖不了组合工具任务。 |
| 配置显式保留 provider/model vs. 自动推断 | 显式保留并校验 | run ID 和 report 可复现，同时避免配置对 trace 事后换标。 |
| mock 指标 vs. live 指标 | 只发布 mock 管线样例 | 不虚构 DeepSeek 成绩；live 实验需要密钥、成本、多次重复和原始产物。 |

## 高频面试问题

**为什么不只看 task success？**

task success 把多种错误压成一个数。误调反映不必要成本，漏调反映能力缺口，幻觉反映 schema 边界，它们对模型和 router 的改进方向不同。

**工具幻觉率为什么不除以全部样本？**

风险只在尝试工具选择时发生，因此分母是 `tool_call` 或 `tool_hallucination` 的决策。没有尝试时定义为 `0.0`。

**如何防止 benchmark 标签和实际模型不一致？**

policy 公开 provider/model 元数据，config 不一致就拒绝运行。trace 从实际 decision/agent 传播，benchmark 不做覆写。

**怎样保证可复现？**

数据、policy、provider、model、seed 和 limit 都进入配置与 run ID；同配置重跑替换轨迹，而不是追加重复行。

**为什么 mock 的 token/延迟会是零？**

mock adapter 不调用 tokenizer，很短的本地调用也可能低于整数毫秒分辨率。这不能解读为 live 模型零成本/零延迟。

**下一步如何做成论文实验？**

扩充并复核数据集，增加必要性分类和分层 schema 暴露，对 prompt gate/小分类器/学习 router 做多 seed、多 provider、消融和置信区间比较。

## 简历表述

> 设计并实现面向多工具生态的 LLM Agent 工具调用决策与评测平台，支持四类调用前动作、可插拔工具注册、DeepSeek/离线模型适配、标准化轨迹记录及批量评测，量化工具误调用、漏调用、幻觉、Token 成本和延迟，为毕业设计中的工具必要性判别与分层路由实验提供可复现基础设施。

## 现场演示顺序

```bash
python3 -m nuc_router.cli ask "计算 6 * 7" --provider mock
python3 -m nuc_router.cli benchmark --dataset datasets/p1/smoke.jsonl --policy prompt-gate --provider mock --output-dir /tmp/nuc-router-demo
python3 -m nuc_router.cli compare /tmp/nuc-router-demo/*.report.json --output /tmp/nuc-router-demo/comparison
python3 -m pytest -q
```

先展示单条路由与工具结果，再展示 trace/report 和 compare 产物，然后解释指标分母与元数据边界。明确说明表格数字是 mock 管线输出，不是 DeepSeek 实测成绩。
