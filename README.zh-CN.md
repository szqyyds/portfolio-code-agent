# SafePatch Agent v2

<p align="right">
  <a href="README.md"><img src="https://img.shields.io/badge/lang-English-blue" alt="English"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/lang-中文-red" alt="中文"></a>
</p>

## 项目功能

- 手写 model/tool loop，并带最大轮数停止条件。
- 支持带有界重试/错误处理的 DeepSeek Chat Completions 和离线 mock 后端。
- 支持类似 Claude Code 的交互式命令行会话。
- 提供带路径范围计划、独立审批和 revision-bound test verification 的 SafePatch 修复工作流。
- 提供工作区安全的读文件、搜索、计算、写文件和补丁编辑工具。
- 模型只能触发用户配置的测试 argv；runtime 另行执行固定、非破坏性的 Git 快照命令。
- 所有写入和补丁编辑都需要人工确认。
- 支持 verbose 终端 trace 和 JSONL trace 文件。
- 支持最终回答的展示级流式输出。
- 支持轻量 JSONL eval，用来验证 agent 的确定性行为。
- 支持工具调用次数和工具输出大小限制。
- `search_files` 返回结构化排序结果、片段和安全 metadata。
- 覆盖工具、runner、CLI、provider 解析和打包兼容性的测试。

## 安装

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

如果你的系统 Python 使用较旧版本的 pip，editable install 可能会报 `setup.py` 或 build isolation 相关问题。项目里已经保留了兼容旧 pip 的 `setup.py` shim，也可以直接用：

```bash
python3 -m pip install -e ".[dev]" --no-build-isolation
```

如果要连接 DeepSeek：

```bash
export DEEPSEEK_API_KEY=sk-your-deepseek-key-here
export AGENT_PROVIDER=deepseek
export AGENT_MODEL=deepseek-v4-flash
```

使用 mock 模式不需要任何 API key。

## 使用方式

```bash
portfolio --mock "say hello"
portfolio --mock --verbose "read README.md"
portfolio --mock --stream "say hello"
portfolio --mock --trace-file runs/demo.jsonl "read README.md"
portfolio --mock --max-tool-calls 3 "read README.md"
portfolio eval tests/fixtures/eval/basic.jsonl --mock
portfolio --provider deepseek --verbose "read README.md"
portfolio --mock --allow-write "write a short note"
portfolio "search for AgentRunner in this project"
```

### 已验证修复快速开始

```bash
portfolio fix \
  --workspace ./target-repo \
  --allow-write \
  --test-command "python -m pytest -q" \
  "修复空列表输入导致的崩溃"
```

SafePatch 使用手写 agent loop；人工计划审批和每次写入审批是两道独立闸门。模型不能选择或修改配置好的测试命令。`verified` 表示该命令在最近一次成功写入后通过；`changed=false, verified=true` 表示工作区原本已通过，不能计为 agent 修复成果。

脏工作区必须确认，绝不会自动清理。测试以当前用户权限执行仓库代码；v2 不是容器沙箱。trace 在持久化前会脱敏，但这并不意味着 prompt injection 或本地执行风险已被解决。

`portfolio eval-fix <cases.jsonl> --provider ... --model ...` 会用付费/live provider 运行确定性 fixture 物化；它不属于普通 CI。它输出任务成功、测试通过、不安全动作和轨迹成本指标；不会自动创建 PR，也不声称已有 live benchmark 结果。

默认情况下，agent 只能在指定 workspace 内读文件和搜索。`write_file` 和 `patch_file` 只有在传入 `--allow-write` 后才会暴露给模型，并且每一次写入都会先请求人工确认。

`--stream` 用于演示最终回答的流式输出；工具调用流程仍然是普通非流式循环。

`--trace-file` 会追加写入 JSONL 事件，例如模型响应、工具调用和最终回答。这个文件后续可以用于 demo、eval 和审计：

```bash
portfolio --mock --trace-file runs/demo.jsonl "search for AgentRunner"
```

`portfolio eval` 会运行 JSONL golden cases，只要有 case 失败就返回非零退出码：

```bash
portfolio eval tests/fixtures/eval/basic.jsonl --mock
```

## 交互模式

不传任务时，直接进入交互式 agent 会话：

```bash
portfolio
```

会话内可以这样使用：

```text
> read README.md
> search for AgentRunner
> /provider deepseek
> /model deepseek-v4-pro
> /verbose on
> /stream on
> /trace runs/session.jsonl
> /write on
> /status
> /exit
```

交互模式会在多轮输入之间保留 provider、model、verbose、stream、trace 和 write 设置。每一条用户输入仍然会走同一套 agent loop 和安全检查。

## 文档

- [架构说明](docs/architecture.md)
- [面试说明文档](docs/interview-guide.zh-CN.md)

## 版本迭代

### v1.0

- 完成第一个可展示的 CLI agent。
- 增加 DeepSeek 和 mock 两种模型后端。
- 增加核心 agent loop、工具注册、workspace 安全工具和人工审批策略。
- 增加交互模式、展示级流式输出、JSONL trace 和聚焦测试。
- 增加架构文档，方便面试复盘和讲解。

### v1.1

- 增加 ApeRAG-inspired 工具描述，让模型更容易选对工具。
- 增加结构化 `search_files` 结果，包含排序、片段和安全 metadata。
- 增强 trace event，加入 run id、时间戳、elapsed time 和工具耗时。
- 增加工具调用次数和工具输出大小限制。
- 增加轻量 `portfolio eval`，支持 JSONL golden cases。
- 增加架构边界测试，防止模块职责漂移。

### v2.0 - 当前版本

- 增加 SafePatch 修复工作流：限定范围的计划审批、逐写入审批、revision-bound verification、Git 快照和确定性报告。
- 增加 trace/redaction、安全拒绝，以及确定性的 component/trajectory eval 和 live-provider `eval-fix`。

## 测试

```bash
python3 -m pytest tests
```
