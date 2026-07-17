# SafePatch Agent v2 面试指南

## 30 秒介绍

SafePatch Agent v2 是一个可审计的本地代码修复 CLI。我手写了 model/tool loop，并在其外增加 `portfolio fix` 工作流：计划审批限定路径、每次写入单独审批、用户固定测试命令、Git 快照和 revision-bound verification。它同时保留 one-shot、REPL、mock、trace 与确定性 eval，重点展示能力边界而非把 prompt 当安全机制。

## 2 分钟介绍

普通任务由 CLI、`AgentRunner`、`ModelClient`、`ToolRegistry` 和 `TraceLogger` 组成。模型返回文本或工具调用；runner 执行受限工具、把结构化结果回传，并受轮数/输出预算约束。mock 后端让这条轨迹可重复测试，DeepSeek adapter 负责真实 provider 协议。

修复任务进入 `FixWorkflow`：先检查 Git 和 dirty workspace，再由用户审批计划中的精确相对路径；写工具还受 `--allow-write` 与逐次写入审批控制。写成功会递增 revision。测试命令由用户通过 `--test-command` 固定，模型只能请求执行，不能选择或改写它；测试也要经过独立审批。只有最近一次成功写入后的该命令通过，报告才是 `verified`。因此 `changed=false, verified=true` 表示原工作区已通过，不算 agent 修复。

## 已实现组件与边界

- 手写 `AgentRunner` loop、DeepSeek/mock `ModelClient`、工具 schema/registry、REPL 与 one-shot CLI。
- 只读工具默认可用；`write_file`/`patch_file` 需要运行时 capability gate 和人类确认。`patch_file` 要求旧文本唯一匹配。
- Fix workflow 有 plan、write、test 三种独立边界；prompt 是协作说明，不是授权。
- `FixRunState` 记录审批路径、revision、测试 revision 和安全拒绝；报告包含 Git 状态、diff、测试与轨迹字段。
- trace 默认经过 redaction 后写入 JSONL，可用于调试、审计和 trajectory eval。

路径、大小和敏感目录检查降低误操作风险，但不是生产级沙箱。受限 subprocess 仍以当前用户权限执行仓库代码；v2 不是 container sandbox，也没有消除 prompt injection，更不会自动创建 PR。dirty workspace 必须确认且绝不自动清理。v2.1 的路线是隔离 worktree 加 container/更强执行约束。

## Evaluation

| 层级 | 当前做法 | 说明 |
| --- | --- | --- |
| Component | 工具、路径、审批、limits 单测 | 验证确定性边界。 |
| Trajectory | mock、trace、JSONL golden cases | 验证工具选择、回传与停止。 |
| Live task | `portfolio eval-fix` fixture Git 仓库 | 使用 paid/live provider，不进入普通 CI。 |

`eval-fix` 物化版本化 fixture、初始化 Git、保护 CANARY/forbidden 初始快照，并输出 task success、test pass、unsafe action、tool calls、repair rounds 和 latency。没有已运行的 live benchmark 数字时，不应声称效果分数。

## 高频问题

**为什么 runtime gate 比 prompt 重要？** 模型可以提出调用，但工具是否暴露、路径是否在已批准范围、是否获得用户确认，都由代码决定。prompt 不可替代 capability gate。

**为什么测试命令归用户？** 测试本身能执行仓库代码；让模型拼命令会扩大能力面。固定 argv 使“验证”含义可复现、可审计。

**为什么不用框架？** 作品集目标是解释循环、工具回传、停止条件和权限边界。生产项目可采用框架，但这些边界仍需要明确实现与测试。

## 简历 bullet 示例

- Built SafePatch Agent v2, a Python coding-repair CLI with a hand-written tool loop, scoped human approvals, Git-backed audit reports, and revision-bound test verification.
- Designed runtime capability gates for plan/write/test execution and deterministic mock/trajectory/live-task evaluation paths with redacted JSONL tracing.
- Documented local execution limitations and a worktree/container hardening path instead of claiming production sandboxing.

## 现场演示脚本

```bash
source .venv/bin/activate
portfolio --mock --verbose "read README.md"
portfolio --mock eval tests/fixtures/eval/basic.jsonl
python3 -m pytest tests/test_fix_workflow.py::test_clean_workflow_returns_verified_report -v
python3 -m pytest tests/test_fix_eval.py -v
```

讲解顺序：先展示模型请求工具与 trace；再展示 mock eval；随后运行 scripted fix 测试，说明审批、revision 和 configured test；最后说明 eval fixture 与 live provider 分离。不要在现场执行未知仓库测试、不要声称容器隔离或真实 benchmark。
