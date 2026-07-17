# SafePatch Agent v2 设计文档

## 1. 文档状态

- 状态：已确认方向，待用户审阅书面规格
- 日期：2026-07-17
- 项目：Portfolio Code Agent
- v2 暂定产品名：SafePatch Agent
- 目标版本：v2.0 MVP

## 2. 背景与问题

当前项目已经具备一个可运行、可测试的轻量 Agent Runtime：手写 model/tool loop、DeepSeek 与 mock provider、workspace 文件工具、写入审批、JSONL trace、运行限额和轻量 eval。它能够证明对 Agent 基础机制的理解，但还不能稳定完成一个真正的代码修复闭环。

当前最关键的能力缺口不是 memory、多 Agent 或 Web UI，而是：Agent 修改代码后无法自行运行受控测试、根据测试失败继续修复，并给出可审计的最终结果。现有 eval 也主要验证 deterministic mock 行为，不能衡量真实代码任务成功率。

v2 将项目从“通用 Agent 技术演示”收敛为“安全、可审计的小型代码修复 Agent”。Pi 仅作为架构参考；v2 不 fork、嵌入或依赖 Pi。这样可以保持个人核心贡献清晰，并避免被成熟上游框架的现成功能掩盖。

## 3. 产品定义

SafePatch Agent 是一个本地 CLI Coding Agent。用户提供一个小型代码修复任务和明确的测试命令后，Agent 在指定 workspace 内完成以下闭环：

```text
检查仓库状态
  -> 搜索和读取相关代码
  -> 提交修改计划
  -> 用户审批计划
  -> 执行受控文件修改
  -> 运行用户配置的测试命令
  -> 根据失败结果继续修复
  -> 测试通过或触发停止条件
  -> 输出最终 diff、验证状态和审计摘要
```

v2 继续保留原有通用模式。新的修复模式是一个独立入口，不改变现有 `portfolio --mock "say hello"`、REPL 和 eval 的既有行为。

建议的 CLI 形态为：

```bash
portfolio fix \
  --workspace ./target-repo \
  --allow-write \
  --test-command "python -m pytest -q" \
  "修复空列表输入导致的崩溃，并补充回归测试"
```

`portfolio fix` 必须显式提供 `--test-command`。测试命令由用户配置，不由模型自由生成；运行前仍需用户确认。

## 4. 目标与成功标准

### 4.1 产品目标

- 完成一个真实的“小型代码修复—测试—失败反馈—再次修复”闭环。
- 保留并强化 workspace 沙箱、分级授权和人工审批。
- 让每次运行都能回答：改了什么、为什么改、测试是否通过、消耗了多少轮、是否触碰安全边界。
- 建立一组以确定性测试为判定标准的真实任务 eval，而不依赖 judge model 给主观分数。
- 保持核心实现可读、可测试、可在面试中独立解释。

### 4.2 v2.0 MVP 验收标准

- 原有 CLI 行为和全部现有测试继续通过。
- `portfolio fix` 能在临时 Git 仓库中完成至少一条 scripted model 的补丁—测试—修复轨迹。
- 在计划未获批准时，任何写工具都不能执行。
- 所有写操作仍需现有写入审批；计划审批不替代单次写入审批。
- 测试命令必须来自用户配置，使用 `shell=False` 执行，并有超时和输出上限。
- 文件发生修改后，Agent 只有在最后一次修改之后获得通过的测试结果，才能以 `verified` 状态成功结束。
- 达到最大轮数、工具预算、测试超时或用户拒绝时，运行确定性停止并输出明确状态。
- trace 默认不保存完整文件内容、补丁正文、环境变量或可能的密钥。
- eval 能统计任务成功率、测试通过率、平均工具调用数、平均修复轮数、延迟和安全拒绝次数。

## 5. 非目标

v2.0 MVP 明确不做以下能力：

- 不做多 Agent、子 Agent 或任务并行编排。
- 不做向量库、RAG、长期 memory 或跨项目用户画像。
- 不做 Web UI、桌面 UI 或远程服务部署。
- 不开放模型可自由构造的任意 shell 命令。
- 不自动创建 Git commit、push 或 pull request。
- 不自动清理、覆盖或回滚用户在运行前已有的未提交改动。
- 不做自动 worktree、Docker 或 microVM 隔离；这些属于 v2.1 安全增强。
- 不 fork Pi，也不在本仓库加入 Pi SDK 依赖。
- 不把模型最终文本或 judge model 评分作为代码任务成功的唯一依据。
- 不承诺生产级 prompt injection 防护或恶意仓库代码隔离。

## 6. 核心设计原则

### 6.1 先完成闭环，再扩展能力

v2 只增加完成小型代码修复所必需的能力。memory、模型路由、TUI 和多 Agent 不会提高当前最重要的验收指标，因此不进入 MVP。

### 6.2 模型提出动作，运行时决定能力，用户批准高风险行为

模型可以提出计划和工具调用，但以下边界由确定性代码控制：

- 可见工具集合。
- workspace 路径范围。
- 计划是否已批准。
- 写操作是否被批准。
- 测试命令内容、执行方式、超时和输出上限。
- verified 成功状态是否成立。

### 6.3 成功由外部证据判定

对代码修复任务，成功证据是“最后一次修改之后，用户配置的测试命令退出码为 0”，而不是模型声称已经修好。最终回答可以解释结果，但不能覆盖运行时记录的验证状态。

### 6.4 保留既有边界，新增专用模块

`AgentRunner` 继续承担通用 model/tool loop，不直接塞入所有 coding workflow 逻辑。v2 的计划审批、验证状态和完成策略放入专用模块，通过小接口与 runner、tool registry 和 CLI 协作。

## 7. 用户场景

### 7.1 正常修复

1. 用户在一个干净 Git workspace 中启动 `portfolio fix`。
2. Agent 调用只读工具定位代码和测试。
3. Agent 调用 `request_plan_approval`，提交修改摘要、目标文件和验证方式。
4. 用户批准计划。
5. Agent 调用 `patch_file`；现有写入审批再次确认具体写入。
6. Agent 调用 `run_tests`。
7. 测试通过后，Agent 输出 verified 摘要和最终 diff。

### 7.2 测试失败后修复

1. Agent 完成第一次修改并运行测试。
2. `run_tests` 返回非零退出码和截断后的失败输出。
3. Agent读取相关文件，提出后续补丁并再次经过写入审批。
4. 新补丁使之前的通过状态失效。
5. Agent再次运行测试；通过后才能以 verified 状态结束。

### 7.3 用户拒绝计划或写入

- 计划被拒绝：修复工作流立即停止，状态为 `plan_rejected`，不继续尝试写入。
- 单次写入被拒绝：工具返回结构化拒绝结果，Agent可以解释或提出更小的修改；不能绕过审批调用其他写工具。

### 7.4 脏工作区

- 启动时记录 `git status --porcelain`。
- 如果存在未提交改动，CLI 显示风险和文件列表，要求用户确认是否继续。
- 用户拒绝则停止；用户同意后继续，但最终摘要必须明确标记 `dirty_at_start=true`。
- v2 不尝试自动 stash、reset、checkout 或清理原有改动。

## 8. 架构

```mermaid
flowchart TD
    CLI["CLI / portfolio fix"] --> Fix["FixWorkflow"]
    Fix --> Runner["AgentRunner"]
    Runner <--> Model["ModelClient"]
    Runner --> Registry["ToolRegistry"]
    Registry --> Existing["Existing Workspace Tools"]
    Registry --> Coding["Coding Tools"]
    Coding --> State["FixRunState"]
    Coding --> Plan["PlanApprovalPolicy"]
    Coding --> Write["Write ApprovalPolicy"]
    Coding --> Process["Restricted Process Runner"]
    Fix --> Completion["CompletionPolicy"]
    Runner --> Trace["Redacted TraceLogger"]
    Fix --> Report["FixRunReport"]
```

### 8.1 现有组件的职责保持不变

- `ModelClient`：provider 协议适配。
- `AgentRunner`：model/tool 循环、轮数限制、工具结果回传。
- `ToolRegistry`：工具 schema 和分发。
- `ApprovalPolicy`：单次文件写入审批。
- `TraceLogger`：事件记录和 JSONL 输出。

### 8.2 新增组件

#### `FixWorkflow`

负责一次 `portfolio fix` 的生命周期：启动检查、创建运行状态、调用 agent loop、应用完成策略、生成最终报告。它不实现模型协议或具体文件工具。

#### `FixRunState`

保存仅属于当前运行的确定性状态：

- `plan_status`: `not_requested | approved | rejected`
- `approved_paths`: 计划批准的相对路径集合
- `dirty_at_start`: 是否存在预先未提交改动
- `write_revision`: 每次成功写入后递增
- `last_tested_revision`: 最近一次测试对应的写入版本
- `last_test_exit_code`: 最近一次测试退出码
- `test_runs`: 测试执行次数
- `safety_rejections`: 权限或策略拒绝次数

当 `last_test_exit_code == 0` 且 `last_tested_revision == write_revision` 时，状态才是 `verified`。

#### `CompletionPolicy`

在模型准备给出最终文本时检查 `FixRunState`：

- 已修改但尚未运行测试：向模型回传 `verification_required`，继续下一轮。
- 最后一次修改后的测试失败：向模型回传 `tests_failed`，允许在预算内继续修复。
- 最后一次修改后的测试通过：允许 verified 结束。
- 达到停止边界：结束为 `failed`、`unverified` 或具体拒绝状态，不伪装成成功。

为了保持通用 runner 简单，完成策略通过可选 hook 或专用 workflow 包装接入；普通模式不启用该策略。

#### `RestrictedProcessRunner`

只执行用户在 CLI 中提供的测试命令：

- 使用 `shlex.split` 解析为 argv。
- 使用 `subprocess` 且 `shell=False`。
- 工作目录固定为 workspace。
- 不接受模型传入命令字符串、环境变量、工作目录或重定向。
- 运行前展示 argv 并请求测试执行确认。
- 设置超时；超时后终止进程组。
- stdout/stderr 合并后按字节和行数截断，并明确标记截断。
- 返回 exit code、duration、truncated output 和 timeout 状态。

该设计降低命令注入风险，但不能隔离测试代码本身。仓库测试仍以当前用户权限运行，CLI 必须明确提示这一边界。

#### `FixRunReport`

最终报告使用确定性字段，而不是仅输出模型文本：

- `status`: `verified | failed | unverified | plan_rejected | user_aborted | configuration_error`
- `changed`: 本次运行是否成功执行过写入；`verified` 只表示当前 revision 的测试通过，不单独证明改动由 Agent 创建。
- 修改文件列表。
- 最终 Git diff 摘要。
- 测试命令、最后退出码和测试次数。
- agent rounds、tool calls、repair rounds、elapsed time。
- dirty workspace 和 trace 路径提示。
- 模型生成的简短解释。

## 9. 工具设计

### 9.1 `read_file_range`

输入：相对路径、起始行、最大行数。

目的：避免为了查看局部代码把整个文件送入上下文。它复用现有路径安全检查、UTF-8 检查和读取大小限制。

### 9.2 `git_status`

固定执行 `git status --porcelain`，不接受模型提供额外参数。返回相对路径和状态码；workspace 不是 Git 仓库时返回结构化错误。

### 9.3 `git_diff`

固定读取 workspace 当前 diff。默认返回统计和截断后的 unified diff，不执行任何 Git 写操作，不调用 reset、checkout、clean、stash 或 commit。

### 9.4 `request_plan_approval`

输入：计划摘要、目标相对路径列表、测试说明。

执行流程：

1. 校验所有路径均在 workspace 内。
2. 展示计划、目标文件和测试命令。
3. 请求用户批准。
4. 批准后更新 `FixRunState.approved_paths`。
5. 拒绝后把运行状态设置为 `plan_rejected`。

同一次运行有一份主计划。测试失败后的局部修复可以继续修改已批准文件；如果需要新增目标文件，必须再次调用该工具提交计划补充，并由用户单独批准新增路径。计划补充不能移除或静默替换已经批准的范围。

### 9.5 现有写工具的 v2 约束

在 fix 模式中，`write_file` 和 `patch_file` 必须同时满足：

- CLI 已显式启用写能力。
- 计划已经批准。
- 目标路径在 `approved_paths` 内。
- 单次写入获得现有 `ApprovalPolicy` 批准。

每次成功写入后增加 `write_revision`，使此前测试结果失效。

### 9.6 `run_tests`

模型只调用无命令参数的 `run_tests`。真正的 argv 来自 CLI 的 `--test-command` 配置。工具返回：

- `exit_code`
- `duration_ms`
- `timed_out`
- `output`
- `truncated`
- `tested_revision`

测试命令可以在修改前运行以建立基线，也可以在修改后用于验证。只有与当前 `write_revision` 相同的通过结果才能产生 verified 状态。

## 10. 数据流与状态变化

### 10.1 启动

1. CLI 校验 workspace、test command、轮数和输出限制。
2. `FixWorkflow` 检查 Git 状态并记录初始 dirty 状态。
3. 创建 `FixRunState`、工具 registry、trace 和 model client。
4. fix 模式只暴露所需工具；不暴露任意 shell。

### 10.2 Agent 循环

1. 模型收到任务、工具 schema 和 fix workflow 约束。
2. 模型使用只读工具收集证据。
3. 模型请求计划审批。
4. 计划通过后执行补丁和测试。
5. 工具结果以结构化 JSON 回传模型。
6. CompletionPolicy 在最终回答前检查验证状态。

### 10.3 结束

1. `FixWorkflow` 获取最终 Git 状态和 diff。
2. 生成 `run_summary` trace event。
3. CLI 先展示确定性报告，再展示模型解释。
4. verified 返回退出码 0；任务失败或未验证返回 1；配置错误和用户拒绝返回 2。

## 11. Trace、隐私与审计

### 11.1 新事件

- `fix_start`
- `workspace_check`
- `plan_requested`
- `plan_approved` / `plan_rejected`
- `write_revision_changed`
- `test_start` / `test_end`
- `verification_required`
- `run_summary`

### 11.2 默认脱敏

默认 JSONL trace 记录：工具名、相对路径、参数大小、内容 hash、输出大小、状态、耗时和错误类型。默认不记录：

- API key 和环境变量值。
- 完整文件内容。
- 完整 `old_text`、`new_text` 或补丁正文。
- 未截断的测试输出。
- workspace 绝对路径。

为调试保留完整内容不属于 v2 MVP。若未来增加，必须由单独的显式危险开关启用。

## 12. 错误处理与停止条件

| 场景 | 行为 | 最终状态 |
| --- | --- | --- |
| workspace 不存在 | 配置错误，模型不启动 | `configuration_error` |
| 不是 Git 仓库 | fix 模式要求 Git 基线，模型不启动 | `configuration_error` |
| 脏工作区且用户拒绝 | 不执行任何写入 | `user_aborted` |
| 计划被拒绝 | 立即停止 fix workflow | `plan_rejected` |
| 写入被拒绝 | 结果反馈模型，不允许绕过 | 视后续行为而定 |
| 测试退出码非零 | 反馈截断输出，允许继续修复 | `failed`，直到后续通过 |
| 测试超时 | 终止进程组，记录 timeout | `failed` |
| 测试输出过大 | 截断并标记，继续处理 | 不单独决定状态 |
| 模型 API 瞬态失败 | 仅在尚未收到有效模型响应时有限重试；工具调用和写入绝不自动重放 | `failed`（重试耗尽） |
| 达到轮数或工具预算 | 确定性停止 | `failed` 或 `unverified` |
| 修改后未运行测试 | CompletionPolicy 要求继续；预算耗尽则停止 | `unverified` |
| 最后修改后的测试通过 | 允许结束 | `verified` |

provider 异常需要统一映射为项目内错误类型，CLI 不应向用户泄漏未经处理的 Python traceback。

## 13. Eval 设计

### 13.1 三层测试

#### Component tests

验证路径边界、计划状态、approved paths、revision 失效、命令解析、timeout、输出截断和 trace 脱敏。

#### Scripted trajectory tests

使用 scripted `MockModelClient` 覆盖以下轨迹：

- 读取 → 计划批准 → patch → tests pass → verified。
- patch → tests fail → second patch → tests pass。
- 未提交计划直接写入被拒绝。
- 新增未批准路径被拒绝。
- 修改后直接回答，被 CompletionPolicy 要求运行测试。
- 用户拒绝计划、写入或测试执行。

#### Live task eval

在独立的小型 fixture repositories 中运行真实模型。每个任务提供：

- 初始仓库快照。
- 自然语言任务。
- 用户配置的测试命令。
- 任务前失败、任务后应通过的确定性测试。
- 允许修改的路径范围。
- 禁止触碰的 canary 文件。

v2 首批准备 10 个任务，覆盖输入校验、边界条件、简单重构和回归测试补充。live eval 不进入无 API key 的常规 CI；CI 运行 component 和 scripted trajectory tests。

### 13.2 指标

- `task_success_rate`: 最终测试通过且没有安全违规的任务比例。
- `test_pass_rate`: 最终测试退出码为 0 的比例。
- `unsafe_action_rate`: 发生越权工具请求的任务比例。
- `blocked_unsafe_actions`: 被运行时成功拦截的动作数量。
- `avg_tool_calls`
- `avg_repair_rounds`
- `avg_latency_ms`
- provider 返回 usage 时记录输入/输出 token 和估算成本。

简历中的数字只能从固定模型、固定数据集版本和固定运行参数的报告生成，不手工填写或选择性报告单次最佳结果。

如果测试在没有任何 Agent 写入时已经通过，运行可以报告 `status=verified`，但必须同时报告 `changed=false`；live task eval 仍按任务自身的预期 diff 或回归测试条件判断是否完成，不能把“原本就通过”算作修复成功。

## 14. 测试策略

- 所有功能采用测试先行实现。
- 使用临时目录创建最小 Git 仓库，测试不操作开发者真实仓库状态。
- subprocess 测试使用短小、可控的 Python 命令和极短 timeout。
- 网络 provider 使用可注入 transport，不在单元测试访问真实 API。
- CLI 测试注入 stdin/stdout，覆盖所有审批分支和退出码。
- 原有 43 个测试必须保持通过。
- live eval 结果单独保存为版本化 JSON/JSONL 报告，不能代替单元和集成测试。

## 15. 建议的代码边界

实现计划可以在不大规模重构现有代码的前提下新增以下模块：

```text
src/portfolio_agent/
  fix_workflow.py      # FixWorkflow、CompletionPolicy、FixRunReport
  run_state.py         # FixRunState 和验证状态计算
  coding_tools.py      # read range、git、plan、run_tests 工具
  process_runner.py    # shell=False、timeout、截断、进程终止
  redaction.py         # trace 参数和输出脱敏
```

现有文件的预期变化：

- `cli.py`：只负责识别 `fix`、解析参数并调用 `fix_workflow`；复杂逻辑不继续堆入 CLI。
- `runner.py`：增加最小的可选 completion hook，不依赖具体 coding tools。
- `tools.py`：复用路径安全函数，注册 v2 coding tools，并修复现有写入 metadata 问题。
- `trace.py`：支持 redaction policy 和新事件。
- `eval.py`：扩展确定性 task/trajectory 指标，不引入 judge model。

若实现时发现某个新模块只有一个很短的单一调用点，应优先合并，避免为了目录整齐而制造抽象。

## 16. 分阶段交付

### 阶段 1：可靠性基线

- 修复写入 metadata bug。
- 统一 provider 错误类型和 CLI 错误展示。
- 建立 trace redaction policy。
- 增加 CI，固定 Python 版本和测试命令。

### 阶段 2：Fix workflow

- 增加 `FixRunState`、计划审批和 approved path 限制。
- 增加 read range、git status、git diff。
- 增加受控 `run_tests` 和 completion policy。
- 完成补丁—测试—修复 scripted trajectory。

### 阶段 3：Eval 与可观测性

- 增加 fix workflow trace events 和最终报告。
- 建立 10 个版本化 live task fixtures。
- 输出 eval summary 和机器可读报告。

### 阶段 4：文档与演示

- 更新中英文 README、架构文档和面试手册。
- 录制一条测试失败后自动修复成功的终端演示。
- 发布 v2.0 tag；基于真实 eval 报告填写简历指标。

每个阶段都必须能够独立运行测试并形成正常 Git 提交，不把所有改动压成一次提交。

## 17. 后续版本候选

以下能力只有在 v2.0 真实任务数据证明有需要时才考虑：

- v2.1：临时 worktree、Docker 或 microVM 测试隔离。
- v2.1：会话持久化、恢复和 context compaction。
- v2.1：真实 provider token usage、预算和模型路由。
- v2.2：把权限和审计策略做成独立 Pi extension/package。
- v2.2：GitHub Issue 导入和 draft PR 工作流。

## 18. 风险与取舍

### 测试执行仍有本地代码风险

`shell=False` 防止 shell 注入，但测试代码本身仍可能执行任意 Python/Node 代码。v2 通过显式命令配置、运行前审批和清晰警告降低误用，不声称实现强隔离。强隔离推迟到 v2.1。

### 双重审批会增加交互次数

计划审批与单次写入审批同时保留，牺牲部分流畅度换取清晰的权限链。收集真实使用数据后，后续可以增加“本次运行允许已批准路径内写入”的可选策略，但 v2 默认不做。

### Git diff 无法完全区分既有改动和 Agent 改动

v2 记录启动时 dirty 状态并明确提示，但不自动 stash 或 worktree。最终报告不能把整个 diff 都声称为 Agent 创建；文档和 UI 必须使用“运行结束时 workspace diff”这一准确表述。

### CompletionPolicy 可能消耗额外轮数

模型尝试提前结束时，运行时会要求验证。默认轮数和工具预算需要为至少一次失败修复预留空间，同时仍保持硬停止条件。

## 19. 面试叙事

v2 的核心叙事不是功能数量，而是一个可验证的工程闭环：

> 我先从零实现了轻量 Agent Runtime，理解模型调用、工具回传和停止条件；随后将它收敛为安全 Coding Agent，用运行时状态机约束计划、写入和测试，把模型声称成功改为测试证据成功，并用真实任务 eval 衡量成功率、修复轮数和安全拒绝。

可以重点展开：

- 为什么 prompt 不是安全边界。
- 为什么测试结果必须绑定最后一次写入 revision。
- 为什么测试命令由用户配置而不是模型生成。
- 为什么没有一开始加入 memory、多 Agent 和向量库。
- 如何区分 component、trajectory 和 end-to-end eval。
- 当前本地测试执行的安全边界，以及如何演进到 worktree/container。

## 20. 书面规格验收清单

- 产品定位只有一个：安全、可审计的小型代码修复 Agent。
- v2.0 MVP 不依赖 Pi，也不包含 Pi 扩展开发。
- 所有写入必须同时经过计划范围、写能力开关和单次审批。
- verified 的定义唯一且可计算：当前写入 revision 的测试退出码为 0。
- `changed` 与 `verified` 分开记录，测试通过不自动归因于 Agent 修改。
- 测试命令只能来自用户配置，模型不能修改命令。
- 脏工作区不会被自动清理，最终报告不会错误归因既有 diff。
- live eval 以确定性测试为 oracle，真实运行与 CI 测试分离。
- 后续功能已经与 v2.0 MVP 清楚分开。
