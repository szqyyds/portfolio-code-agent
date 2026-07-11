# Portfolio Code Agent 面试准备手册

这是一份围绕当前代码编写的面试参考资料。它的目标不是把项目包装成生产级 Copilot，而是帮助你清楚地讲出：这个 agent 已经解决了什么、为什么这样设计、它的边界在哪里，以及下一步会怎样演进。

## 先记住这句话

> Portfolio Code Agent 是一个轻量级本地 CLI agent。我手写了模型调用、工具调用、结果回传和停止条件的闭环，并把文件权限、人工确认、运行 trace、成本边界和离线评测放进同一个可运行、可测试的项目里。

这句话适合开场。它同时说明了项目定位、技术核心和工程意识。

## 30 秒和 2 分钟介绍

### 30 秒版本

这是一个用 Python 写的本地命令行 agent，入口是 `portfolio`。用户给出任务后，模型可以选择读取、搜索、计算或编辑 workspace 内的文本文件。核心不是简单调用大模型，而是手写 agent loop：模型决定是否调用工具，工具结果再回传给模型，直到得到最终回答。写操作默认关闭，即使开启也要经过路径沙箱和人工确认。项目同时提供 DeepSeek 和 mock 后端、JSONL trace、运行限额和离线 eval，方便演示、测试和复盘。

### 2 分钟版本

我把项目拆成六个边界：CLI、AgentRunner、ModelClient、ToolRegistry、ApprovalPolicy 和 TraceLogger。CLI 只负责参数、REPL 和运行配置；`AgentRunner` 负责 observe -> act -> observe 循环；模型层把 DeepSeek 和 mock 统一为同一种返回结构；工具层集中管理 schema、参数校验和 workspace 安全；审批层把写入决策独立出来；trace 层记录人类可读日志和结构化 JSONL。

一次任务最多执行 6 轮。模型返回工具调用时，runner 执行工具并把成功或错误结果结构化回传；模型返回非空文本时结束；达到轮数或触发运行限额时失败。文件写入采用两层授权：写工具默认不进入模型可见的 schema，只有 `--allow-write` 或 REPL 的 `/write on` 才开启；即使模型发起写操作，仍会显示路径、动作和字节数，等待用户确认。

我没有把它说成生产级 coding agent。当前没有持久化 memory、重试策略或 shell 执行，也只能写 UTF-8 文本，不生成 Word/PDF。这些边界是有意识保留的：先把一个小而完整、可测试、可解释的 agent 做扎实，再按风险和价值扩展。

## 项目定位与边界

### 已实现

- 本地 CLI 与交互式 REPL，命令为 `portfolio`。
- DeepSeek Chat Completions 与确定性 mock 后端。
- 手写模型/工具循环，默认最大 6 轮。
- `read_file`、`search_files`、`calculator`、`write_file`、`patch_file` 五个工具。
- workspace 路径沙箱、敏感目录拦截、读写大小限制。
- 写权限开关和每次写入的人工确认。
- `--verbose` 人类可读 trace、`--trace-file` JSONL trace。
- 工具调用数、单次工具输出、累计工具输出的运行限额。
- JSONL golden cases 与 deterministic mock eval。
- 工具、runner、CLI、模型适配和架构边界测试。

### 明确不做或尚未做

- 不执行 shell 命令；因此不会为了完成任务绕过安全边界执行任意代码。
- 不支持 `.docx`、PDF 等二进制文档生成；当前写工具只写 UTF-8 文本。
- 没有持久化 memory、向量库、数据库或多 agent 编排。
- DeepSeek 请求有 60 秒 timeout，但还没有 retry、circuit breaker 或精确 token 账单统计。
- 没有网页 UI；CLI 是有意选择的最小交互面。

面试时把这些边界主动讲出来，比声称“什么都能做”更加分。它说明你知道能力、权限和可靠性不能混为一谈。

## 架构和数据流

```text
CLI / REPL
    -> AgentRunner
        -> ModelClient (DeepSeek or Mock)
        -> ToolRegistry
            -> Workspace tools
            -> ApprovalPolicy (write only)
        -> TraceLogger
```

| 模块 | 文件 | 责任 | 面试时的讲法 |
| --- | --- | --- | --- |
| CLI | `src/portfolio_agent/cli.py` | 参数、REPL、provider/model、workspace 和运行开关 | 把交互与编排分开，CLI 不直接操作文件。 |
| AgentRunner | `src/portfolio_agent/runner.py` | loop、停止、工具回传、运行限额 | 编排层只依赖统一接口，不绑定某一家模型。 |
| ModelClient | `src/portfolio_agent/model_client.py` | DeepSeek 协议转换与 mock | 新增模型厂商只需要新增 adapter。 |
| ToolRegistry | `src/portfolio_agent/tools.py` | schema、分发、输入验证、文件边界 | 工具是明确契约，而不是在 prompt 中约定。 |
| ApprovalPolicy | `src/portfolio_agent/approval.py` | 写操作的人类确认 | 把权限决策从业务工具中抽离，便于替换为企业策略。 |
| TraceLogger | `src/portfolio_agent/trace.py` | verbose 与 JSONL 事件 | 同一运行轨迹同时服务调试、审计和 eval。 |
| RunLimits | `src/portfolio_agent/limits.py` | 工具调用和输出预算 | 先控制最危险的上下文膨胀点。 |
| Eval | `src/portfolio_agent/eval.py` | JSONL case 加载和执行 | 用确定性 mock 把行为回归测试化。 |

### 为什么不直接在 CLI 里调用 DeepSeek？

因为那会把参数解析、API 协议、工具执行、权限判断和日志缠在一起。当前拆分后：

- `AgentRunner` 不知道 HTTP、API key 或 Chat Completions 的消息格式。
- `ModelClient` 不知道文件路径是否安全。
- `ToolRegistry` 不知道命令行参数来自哪里。
- `ApprovalPolicy` 不关心模型是谁。

这使 mock 测试、替换模型和新增工具都变成局部修改。

## Agent Loop：observe -> think -> act -> observe

项目没有把“think”暴露成模型推理文本，而是把它体现为模型的下一步决策：回答，或发起一个或多个工具调用。

```text
1. Observe: 收到用户任务、runtime context 与可用工具 schema。
2. Think: 模型决定直接回答，或返回 tool call。
3. Act: runner 经 ToolRegistry 执行工具。
4. Observe: 工具结果序列化为 function_call_output，回传给模型。
5. Repeat: 得到最终文本，或触发停止条件。
```

### 停止条件和错误恢复

| 场景 | 当前行为 | 设计理由 |
| --- | --- | --- |
| 模型返回非空文本 | 记录 `final` event 并结束 | 正常成功路径。 |
| 模型返回工具调用 | 执行后把结果回传 | 让模型基于真实环境继续决策。 |
| 工具执行失败 | 返回 `{ok: false, error: ...}` 给模型 | 失败成为可恢复上下文，而不是立即中断整个任务。 |
| 达到 `max_rounds` | 抛出 `AgentError` | 防止模型循环调用工具。默认是 6。 |
| 达到工具或输出限额 | 立即报错 | 防止工具结果持续挤占上下文和成本预算。 |
| 模型空回答且无工具 | 请求一次最终回答，仍受最大轮数限制 | 避免无声结束。 |

### HITL 怎样设计？

HITL 不是“模型说自己会小心”，而是可执行的权限链：

1. 默认 `allow_write=False`，写工具不出现在 tool schema 中。
2. 用户显式开启 `--allow-write` 或 `/write on` 后，模型才看得到写工具。
3. 每次 `write_file` 或 `patch_file` 生成 `WriteRequest`。
4. `InteractiveApprovalPolicy` 展示目标路径、write/overwrite 动作和字节数。
5. 只有用户输入 `y` 或 `yes`，文件才真正落盘。

这也是一个好回答模板：**模型可以提出动作，但系统决定是否允许，用户决定是否执行。**

## 工具设计与安全

### 工具契约

每个 `Tool` 有稳定 `name`、面向模型的 `description`、JSON-schema 风格的 `parameters`、`handler` 和 `is_write` 标记。description 采用四段式：`Use when`、`Do not use when`、`Success`、`Failure`。

这样做的原因是：模型常见问题不是“没有工具”，而是“工具选错、参数错、对失败条件没有预期”。把选择条件和失败形态写进 schema，比只写一句工具名稳定得多。

| 工具 | 用途 | 关键约束 |
| --- | --- | --- |
| `read_file(path)` | 读取已知文本文件 | 仅 UTF-8、仅 workspace、最大 120 KB。 |
| `search_files(query, glob?)` | 按文件名或内容检索 | 最大 20 个结果，返回排序片段和安全 metadata。 |
| `calculator(expression)` | 简单算术 | AST 白名单，不执行变量、函数、导入或任意代码。 |
| `write_file(path, content, overwrite?)` | 创建完整文本文件 | 开关 + 审批 + 路径与大小校验。 |
| `patch_file(path, old_text, new_text)` | 精确修改一段文本 | `old_text` 必须唯一匹配，否则拒绝写入。 |

### 为什么 `patch_file` 比整文件重写更好？

模型重写整文件容易遗漏无关内容、破坏格式或覆盖人工改动。`patch_file` 把写入范围缩小到可验证的 diff：旧文本必须存在且只出现一次；0 次或多次匹配都失败。它不是万能编辑器，但对 coding agent 来说是一个低风险默认动作。

### 路径与数据边界

文件工具拒绝绝对路径、`..`、隐藏目录和敏感目录，例如 `.git`、`.env`、`.venv`、`node_modules`。读、写、搜索都有限额。模型即使产生恶意或错误的参数，也必须经过这些确定性检查。

这里要诚实说明一个限制：如果用户想“保存到桌面”，应把 `--workspace ~/Desktop` 作为显式授权；当前 agent 不会从项目 workspace 跳出去写桌面。并且 `.docx` 不等于文本后缀，生成 Word 文档应新增独立的 `create_docx` 工具，而不是滥用 `write_file`。

## Context 与成本工程

### 当前已经做了什么

- system prompt 只包含角色、安全边界和运行时 provider/model，没有堆大量说明。
- 文件读取最大 120 KB，搜索最多 20 条结果，防止一次工具调用塞进过多上下文。
- `RunLimits` 可限制工具调用数、单次输出字符数、累计输出字符数。
- 累计字符数按约 `4 characters = 1 token` 估算，用于轻量 token guard。
- trace 写到 JSONL，而不是把过往任务无限塞回对话。
- mock 后端让 demo、单测和 eval 不消耗 API token。

### 被问到“上下文分层和 memory 怎么做”时

可以这样回答：当前版本刻意不持久化 memory，避免在一个小项目里引入没有治理的数据层。但我会按三层演进：

| 层级 | 内容 | 存储与召回建议 |
| --- | --- | --- |
| Working memory | 当前任务、最近工具输出、运行限额 | 只保留本轮上下文；工具输出继续截断。 |
| Episodic memory | 完成任务的 trace、结果、用户确认动作 | 以 JSONL/SQLite 按时间和 workspace 索引，按任务相似度或 metadata 召回。 |
| Semantic memory | 稳定项目知识、用户偏好、工具说明 | 明确来源、版本和 TTL；检索后再按需读取，不全量注入。 |

“什么值得存”的标准是：它是否稳定、可复用、经过验证、且不会带来隐私或过期风险。工具原始输出、失败的临时推理、含敏感信息的内容不应长期保存。遗忘策略可以是 TTL、项目变更失效、用户删除和容量上限。

### 模型路由与成本下降

当前只有一个真实 provider，因此没有实现模型路由。生产化时可以：简单状态查询和分类走小模型；复杂多工具任务走强模型；对重复查询做 trace/result cache；先搜索再读取；对长文件做摘要或分块。关键原则是**先减少不必要上下文，再谈换更便宜的模型**。

## 模型适配与 provider 扩展

内部用 `ModelRequest`、`ModelResult` 和 `ToolCall` 抹平差异。`DeepSeekChatClient` 负责把内部 tool schema 转成 Chat Completions 的 function tools，把模型返回转回统一对象；`MockModelClient` 用确定性规则模拟常见工具流程。

接入新厂商时：

1. 新建一个 `ModelClient` 实现。
2. 把对方的工具调用格式映射为 `ToolCall`。
3. 把工具输出映射回对方要求的 message 格式。
4. 在 CLI provider routing 中注册该实现。
5. 用可注入 transport 或 mock 响应测试协议转换。

这比让 runner 里充满 `if provider == ...` 更容易维护。

## Trace、Eval 与治理

### Trace 能回答什么？

`TraceLogger` 为每次运行生成 `run_id`，并记录 UTC timestamp、elapsed time；工具事件还记录 duration。核心事件是：

- `model_response`：第几轮、模型文本或提出的工具调用。
- `tool_call`：工具名、参数、结构化成功/失败结果、耗时。
- `final`：最终回答。

`--verbose` 适合现场看流程，`--trace-file runs/demo.jsonl` 适合审计、问题复盘和离线分析。审计时至少检查：工具是否越权、拒绝是否被正确处理、异常调用次数、工具输出是否过大、同类任务的耗时和失败率。

### Eval 怎么做？

当前 `portfolio eval cases.jsonl --mock` 支持 JSONL golden cases。每条 case 可定义：

```json
{"name":"read-readme","task":"read README.md","mock":true,"expect_contains":"Mock answer","expect_tool_calls":["read_file"]}
```

它会验证最终文本包含预期片段、工具调用序列是否匹配、是否在配置轮数内结束。失败会返回非零 exit code，适合 CI。

面试时可把评测分成三层：

| 类型 | 要测什么 | 当前对应物 |
| --- | --- | --- |
| Component eval | 单个工具的路径、大小、格式和参数边界 | `test_tools.py`、`test_limits.py`。 |
| Trajectory eval | 是否选择正确工具、工具出错后是否可恢复、是否停止 | JSONL eval + mock runner 测试。 |
| End-to-end eval | 从 CLI 参数到最终输出的用户路径 | `test_cli.py` 与真实 DeepSeek smoke test。 |

golden dataset 不应只手写“成功样例”。应从真实 trace 中抽取高频任务和失败案例，脱敏后人工标注预期工具轨迹；把路径逃逸、超大文件、覆盖写入、空搜索、模型空回答等边界也放进去。

## 可靠性工程：当前状态与优先级

面试时不要说“已经有六件套”，而是把完成度讲清楚。

| 维度 | 当前状态 | 下一步 |
| --- | --- | --- |
| Idempotency | `patch_file` 唯一匹配，写入需显式 overwrite | 为写入增加 operation id、内容 hash 和重放保护。 |
| Timeout | DeepSeek HTTP 请求默认 60 秒 timeout | 细分 connect/read timeout，记录超时指标。 |
| Retry | 未实现 | 仅对网络瞬态错误指数退避；写操作必须避免盲目重试。 |
| Cost guard | 工具次数和输出限额已实现 | 接入真实 provider token usage、请求预算和模型路由。 |
| Permission tier | 只读默认、写入 opt-in、每次审批 | 增加按工具/目录/用户角色的权限策略。 |
| Observability | verbose、JSONL、run_id、duration 已实现 | 加失败率、延迟、成本聚合指标与脱敏策略。 |

这张表体现的是工程判断：先实现确定性、低成本且能控制风险的部分，再补需要外部系统和运营策略的能力。

## 高频追问与回答模板

### 为什么不用 LangChain 或 LangGraph？

作品集的目标是展示我理解 agent 的基本运行机制，而不是把框架 API 串起来。手写 loop 让我能解释消息如何组织、工具如何返回、最大轮数在哪里检查、错误如何回传。生产项目是否使用框架取决于团队需求；即使使用框架，这些底层边界仍然要理解。

### 为什么模型不能直接写文件？

模型只负责提出工具调用，真正的能力由 runtime 授权。写工具默认不可见，路径必须在 workspace 内，每次落盘还要人确认。这是 capability-based design：prompt 不是安全边界，代码里的权限检查才是。

### 工具选错怎么办？

先通过结构化 description 说明适用与不适用场景；运行时参数校验和错误结果会反馈给模型；最后通过 trajectory eval 收集常见选错路径。对于高风险工具，宁可拒绝也不进行猜测式执行。

### 为什么工具错误不直接终止？

文件不存在或搜索参数不对，常常可以由模型修正。把 `ToolError` 结构化回传给模型能保留恢复机会；但达到轮数、预算或权限边界时必须停止，避免无限尝试。

### 如何防止 prompt injection？

当前项目的关键防线不是让模型“忽略恶意文本”，而是把能力限制在工具层：无 shell、路径沙箱、敏感目录拦截、写入审批和大小限制。未来还会对工具输出做不可信内容标记和敏感信息脱敏，但不能把 prompt injection 说成已经被完全解决。

### 为什么 `search_files` 要有排序和截断？

模型需要相关证据，而不是整个磁盘内容。排序、snippet、最大结果数和 metadata 让它先定位，再按需读取文件；这同时改善工具选择、上下文质量和 token 成本。

### mock 的价值是什么？

mock 不是为了伪造模型能力，而是为了让 agent 编排可重复测试。它可以稳定地产生“请求工具 -> 接收工具结果 -> 最终回答”的轨迹，因此不用 API key、不受网络波动影响，也能验证 runner 和 CLI。

### 为什么 status 类问题不发给模型？

provider 和 model 是运行时事实，不应让模型猜。CLI 本地读取当前配置并用自然语言回答，例如“当前模型是 deepseek-v4-flash，由 deepseek 提供服务。”这样既省一次调用，也避免模型自称错误的产品或模型。

### 这个项目最值得展示的是什么？

小而完整、边界清楚、不过度承诺。它不是只有 prompt 或单次 API 调用，而是把 agent loop、工具契约、权限、人类确认、trace、eval 和测试串成一个可运行闭环。

## 现场演示脚本

演示前在项目目录启动虚拟环境，并准备一个小 workspace。优先用 mock，避免网络和 API key 影响节奏。

```bash
source .venv/bin/activate
portfolio --mock --verbose "read README.md"
```

讲解点：第一轮模型请求 `read_file`，工具成功后第二轮模型基于结果回答。

```bash
portfolio --mock --trace-file runs/demo.jsonl "search for AgentRunner"
portfolio eval tests/fixtures/eval/basic.jsonl --mock
```

讲解点：前者展示审计数据，后者展示可重复验证，而不是只靠手工截图。

```bash
portfolio --mock
> /status
> /write on
> create a short note
```

讲解点：`/write on` 只是让写工具可见；真正写入时还会弹出审批。不要在现场演示覆盖已有文件，避免等待或误操作。

## 面试前检查清单

- 能在 30 秒内说清项目目标和边界。
- 能画出 CLI -> Runner -> Model -> Tools -> Trace 的流程。
- 能解释一次工具调用的输入、输出和停止条件。
- 能说出写入权限的两层控制和 workspace 沙箱。
- 能区分“当前已经实现”和“下一步会做”。
- 能运行 mock demo、trace demo 和 eval demo。
- 不把 mock 说成模型效果评测，不把 timeout 说成完整可靠性方案，也不把文本写入说成 Word 文档生成。

## 结尾话术

> 这个项目让我把 agent 从“调用一个模型 API”拆成了可验证的工程问题：编排、工具契约、权限、上下文、成本和观测。现在它的规模还小，但每个扩展点都有明确边界；后续我会优先补可靠性和评测，再考虑 memory 或更重的 RAG、多 agent 能力。
