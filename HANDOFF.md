# NUC-Router Lab 交接文档

> 面向一个没有任何会话上下文的新对话。最后更新：2026-07-20。

## 1. 当前任务与已完成内容

本项目最初是 SafePatch 代码修复 Agent，但用户认为它偏 Demo、与毕业设计方向不匹配。已完成一次**完整重构**，新项目定位为：

> **NUC-Router Lab**：用于研究和演示 LLM Agent 在多工具环境中“是否调用工具”的四动作决策，并产出可复现实验 trace 和指标的轻量实验平台。

核心研究对应开题报告中的 P1：

- `direct_answer`
- `tool_call`
- `request_info`
- `cannot_answer`

实现已本地合并回根目录 `main`：

```text
项目根目录：/Users/shanziqi/program/agent
当前分支：main
HEAD：e071694 docs: refresh mock benchmark result
合并方式：从 codex/nuc-router-mvp 快进合并
```

已完成的功能：

- 新 Python 包 `nuc_router`，命令名为 `nuc-router`，发行包名为 `nuc-router-lab`，版本 `0.1.0`。
- 6 个本地确定性工具：`calculator`、`weather_lookup`、`knowledge_search`、`order_lookup`、`exchange_rate`、`document_search`。
- 3 个策略：`never-call`、`always-call`、`prompt-gate`。
- 2 个 provider：离线确定性 `mock` 与真实 DeepSeek Chat Completions。
- 单决策、最多单工具调用的 Agent；每次运行生成带 provider/model/token/延迟/schema token 的 `RunTrace`。
- JSONL trace 版本为 `1.0`，支持写盘前递归凭据脱敏。
- 40 条 P1 smoke 数据：四种动作各 10 条，覆盖 6 个工具。
- `benchmark` 会输出逐样本 JSONL trace 和汇总 JSON；`compare` 会输出稳定列顺序的 CSV/Markdown。
- CLI：`ask`、`demo`、`benchmark`、`compare`。
- 中英文 README、架构文档、中文实验指南、中文面试指南和简历项目描述。
- 已删除旧的 `src/portfolio_agent/`、`portfolio` CLI、SafePatch 专用测试和 fixture；旧实现仍保存在 Git 历史中。

重要文档：

- [README.md](README.md)
- [README.zh-CN.md](README.zh-CN.md)
- [架构说明](docs/architecture.md)
- [实验指南](docs/experiment-guide.zh-CN.md)
- [面试说明](docs/interview-guide.zh-CN.md)

## 2. 当前卡点与下一步

### 当前状态

代码已完成、已本地合并回 `main`，合并后验收通过。接下来只剩将 `main` 推送到远程，并清理已合并的 NUC-Router 临时 worktree/feature branch。

根目录 `main` 状态：

```text
/Users/shanziqi/program/agent
main -> e071694
未追踪文件：tests/test_error_1.py ... tests/test_error_5.py
```

`test_error_*.py` 是用户之前自行准备的 bug 演示文件，属于用户现有内容。不要删除、覆盖或把它们误带入 NUC-Router 提交。

### 建议的下一步

若当前会话尚未完成集成收尾，按以下顺序执行：

```bash
cd /Users/shanziqi/program/agent
python3 -m pytest -q
git push origin main
git worktree remove .worktrees/nuc-router-mvp
git worktree prune
git branch -d codex/nuc-router-mvp
```

随后继续毕业设计 P2，而不是增加无关的产品功能：

- 扩展到 20/100 工具注册表；
- 实现 Full Schema、Embedding/BM25 Top-k、Server/Tool 两级路由；
- 用相同 trace/metrics 跑消融；
- 接入 BFCL/When2Call 子集；
- DeepSeek live 实验应固定模型、温度、种子、预算并保存原始 run 产物。

## 3. 最后一次独立验收

在合并后的根目录 `main` 上已执行：

```bash
python3 -m pytest -q
# 90 passed

PYTHONPYCACHEPREFIX=/tmp/nuc-router-release-pyc \
  python3 -m compileall -q src tests setup.py

python3 -m nuc_router.cli ask "计算 6 * 7" --provider mock
# calculator -> 42

python3 -m nuc_router.cli ask "北京天气如何" --provider mock
# weather_lookup -> Beijing / sunny / 22

python3 -m nuc_router.cli benchmark \
  --dataset datasets/p1/smoke.jsonl \
  --policy prompt-gate \
  --provider mock \
  --output-dir /tmp/nuc-router-final.e13RtZ/runs

python3 -m nuc_router.cli compare \
  /tmp/nuc-router-final.e13RtZ/runs/p1-smoke.prompt_gate.mock.mock-router-v1.seed-0.report.json \
  --output /tmp/nuc-router-final.e13RtZ/reports/comparison

git diff --check
```

mock benchmark 产出 40 条 trace。最新 README 中的 mock 示例指标为 task success `0.350`，仅验证管线，**不是 DeepSeek 或真实 LLM 的效果结论**。

未运行 live DeepSeek：需要用户的 `DEEPSEEK_API_KEY`、网络，并会产生 API 费用。文档没有声称跑过 live benchmark。

## 4. 绝对不要再踩的坑

### Git / worktree

- 不要误删根目录未追踪的 `tests/test_error_*.py`。
- 在确认 `main` 已推送且测试通过前，不要移除 `nuc-router-mvp` worktree 或删除 `codex/nuc-router-mvp`；完成后应清理它们。
- `.worktrees/safepatch-v2` 是更早的旧 worktree，保留未动；没有用户明确要求不要清理。
- `docs/superpowers/` 和 `.superpowers/` 被 Git 忽略；里面的计划/进度不会随分支提交，交接时不要误以为它们丢失。

### 命令与打包

- 新命令是 `nuc-router`，旧 `portfolio` 已不存在；不要继续给用户旧的 `portfolio fix` 指令。
- 在未安装 editable package 时，可靠运行方式是：

  ```bash
  python3 -m nuc_router.cli ask "计算 6 * 7" --provider mock
  ```

- `python3 -m pip install -e . --no-build-isolation` 已验证可安装，但用户机器的 launcher 目录可能不在 `PATH`；不要仅因 `nuc-router: command not found` 就重做项目，先检查 `PATH` 或使用 `python3 -m`。
- `experiments/configs/p1_mock.json` 是可版本化的参数记录，不是 CLI 配置文件；当前 CLI **没有** `--config` 选项。

### 实验解释

- mock provider 是确定性规则，不是 LLM，也不是质量基线。它的准确率、0 token、近 0 延迟都不能写成真实模型结果。
- benchmark 的 provider/model metadata 必须来自实际 policy/client；不要重新引入“config 字符串覆盖真实 trace metadata”的做法。
- `RunTrace.success` 只表示运行流程正常结束；实验的 task success 还必须检查 gold action，工具任务还必须检查 gold tool。
- 工具幻觉率的分母是“尝试工具选择”的样本，而不是所有样本；zero denominator 返回 `0.0`。

### 安全与跨模块边界

- JSONL 写盘必须继续经过递归脱敏。已覆盖 `api_key`、password、token、authorization、`secret`、`client_secret`、`sk-...` 以及自由文本赋值形式；任何扩展 trace 字段时都不要绕过 `JsonlTraceWriter`。
- mock provider 会输出中文城市，天气工具必须保留 `北京/上海/深圳` 到英文 fixture key 的别名归一化；否则 CLI 和 smoke benchmark 会重新失败。
- calculator 不是任意 Python 执行器。必须保留 AST allowlist 和所有资源边界：表达式长度、节点数、深度、常量绝对值、指数绝对值、**每一步中间计算结果**的有限性和绝对值上限。此前只检查最终结果，嵌套幂会绕过限制。
- 不要新增框架、向量数据库、YAML 配置或 GUI 来“显得更完整”；当前 MVP 的目标是可复现的工具调用实验基础设施。

## 5. 关键提交

feature branch 的主要提交（从旧到新）：

```text
c6c155d feat: add NUC-Router domain model and tools
78f2921 feat: add tool-use decision policies
65d3af8 fix: validate mock tool decisions
4fab041 feat: add instrumented tool decision agent
796ff61 fix: redact credentials in trace text
c61ec5d feat: add reproducible tool-use benchmarks
6d60d00 fix: preserve benchmark policy metadata
559db5d feat: expose NUC-Router research CLI
b5a41ec test: cover CLI error paths
467349c refactor: release NUC-Router Lab MVP
d78f536 fix: harden demo tools and trace redaction
f6db6bd fix: bound intermediate calculator results
e071694 docs: refresh mock benchmark result
```

## 6. 给新会话的第一句话建议

先读取本文件并检查 `git status`。若用户要求运行项目，在项目根目录执行：

```bash
cd /Users/shanziqi/program/agent
python3 -m nuc_router.cli ask "计算 6 * 7" --provider mock
```

不要从 Git 历史中的旧 SafePatch 代码继续开发。
