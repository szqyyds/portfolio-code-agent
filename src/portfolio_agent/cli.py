from __future__ import annotations

from pathlib import Path
from typing import List, Optional, TextIO
import argparse
import os
import shlex
import subprocess
import sys

from .approval import InteractiveApprovalPolicy, InteractiveFixApprovalPolicy
from .eval import load_cases, load_fix_cases, run_eval, run_fix_eval, write_fix_eval_report
from .errors import AgentError
from .fix_workflow import FixConfig, FixRunReport, run_fix
from .limits import RunLimits
from .model_client import DeepSeekChatClient, MockModelClient
from .runner import AgentRunner
from .tools import build_default_registry
from .trace import TraceLogger


DEFAULT_DEEPSEEK_MODEL = "deepseek-v4-flash"
PROVIDERS = {"deepseek", "mock"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="portfolio", description="Run the Portfolio Code Agent.")
    parser.add_argument("task", nargs="*", help="Task for the agent to perform. Omit to enter interactive mode.")
    parser.add_argument("--mock", action="store_true", help="Use the deterministic mock model.")
    parser.add_argument(
        "--provider",
        choices=sorted(PROVIDERS),
        default=None,
        help="Model provider for real runs.",
    )
    parser.add_argument("--model", default=None, help="Model name. Defaults depend on provider.")
    parser.add_argument("--verbose", action="store_true", help="Print model/tool trace events.")
    parser.add_argument("--stream", action="store_true", help="Stream the final answer to stdout.")
    parser.add_argument("--trace-file", default=None, help="Append structured trace events to a JSONL file.")
    parser.add_argument("--allow-write", action="store_true", help="Expose write_file with approval.")
    parser.add_argument("--test-command", default=None, help="User-controlled test command for portfolio fix.")
    parser.add_argument("--test-timeout", type=float, default=120.0, help="Test timeout in seconds for portfolio fix.")
    parser.add_argument("--eval-report", default=None, help="Write portfolio eval-fix metrics as JSON.")
    parser.add_argument("--workspace", default=".", help="Workspace root for file tools.")
    parser.add_argument("--max-rounds", type=int, default=6, help="Maximum agent tool-call rounds.")
    parser.add_argument("--max-tool-calls", type=int, default=None, help="Maximum tool calls per run.")
    parser.add_argument("--max-tool-output-chars", type=int, default=None, help="Maximum characters in one tool output.")
    parser.add_argument(
        "--max-total-tool-output-chars",
        type=int,
        default=None,
        help="Maximum total characters across tool outputs per run.",
    )
    return parser


def main(
    argv: Optional[List[str]] = None,
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = build_parser()
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).resolve()
    if not workspace.exists() or not workspace.is_dir():
        print("Workspace does not exist: {0}".format(workspace), file=stderr)
        return 2

    trace_file = Path(args.trace_file).resolve() if args.trace_file else None
    try:
        provider = _resolve_provider(args.mock, args.provider)
        model = _resolve_model(provider, args.model)
        limits = _limits_from_args(args)
    except ValueError as exc:
        print(str(exc), file=stderr)
        return 2
    if not args.task:
        return run_repl(
            provider=provider,
            model=model,
            workspace=workspace,
            verbose=args.verbose,
            stream=args.stream,
            trace_file=trace_file,
            allow_write=args.allow_write,
            max_rounds=args.max_rounds,
            limits=limits,
            stdin=stdin or sys.stdin,
            stdout=stdout,
            stderr=stderr,
        )

    if args.task[0] == "fix":
        task = " ".join(args.task[1:]).strip()
        if not task:
            print("portfolio fix requires a task", file=stderr)
            return 2
        if not args.allow_write:
            print("portfolio fix requires --allow-write", file=stderr)
            return 2
        if not args.test_command:
            print("portfolio fix requires --test-command", file=stderr)
            return 2
        if args.test_timeout <= 0:
            print("--test-timeout must be positive", file=stderr)
            return 2
        try:
            test_argv = shlex.split(args.test_command)
        except ValueError as exc:
            print("Invalid --test-command: {0}".format(exc), file=stderr)
            return 2
        if not test_argv:
            print("--test-command must produce a non-empty argv", file=stderr)
            return 2
        try:
            model_client = _build_model_client(provider, model)
        except ValueError as exc:
            print(str(exc), file=stderr)
            return 2
        trace = TraceLogger(
            verbose=args.verbose,
            stream=stdout,
            trace_file=trace_file,
            context={"provider": provider, "model": model, "mode": "fix"},
        )
        report = run_fix(
            task=task,
            model_client=model_client,
            workspace=workspace,
            write_approval_policy=InteractiveApprovalPolicy(stdin=stdin, stdout=stdout),
            fix_approval_policy=InteractiveFixApprovalPolicy(stdin=stdin, stdout=stdout),
            trace=trace,
            allow_write=True,
            max_rounds=args.max_rounds,
            limits=limits,
            config=FixConfig(test_argv=test_argv, test_timeout=args.test_timeout),
        )
        target = stdout if report.status == "verified" else stderr
        _print_fix_report(report, target)
        return _fix_exit_code(report.status)

    if args.task[0] == "eval-fix":
        if len(args.task) != 2:
            print("Usage: portfolio eval-fix <cases.jsonl> [--mock]", file=stderr)
            return 2
        try:
            cases = load_fix_cases(Path(args.task[1]))
            summary = run_fix_eval(
                cases,
                model_factory=lambda: _build_model_client(provider, model),
                max_rounds=args.max_rounds,
            )
            if args.eval_report:
                write_fix_eval_report(summary, Path(args.eval_report).resolve())
        except (
            ValueError,
            AgentError,
            OSError,
            subprocess.CalledProcessError,
        ) as exc:
            print(str(exc), file=stderr)
            return 2
        for attempt in summary.attempts:
            detail = "" if attempt.passed else " - {0}".format(attempt.error)
            status = "PASS" if attempt.passed else "FAIL"
            print(
                "[{0}] {1}{2}".format(status, attempt.name, detail),
                file=stdout,
            )
        print("task_success_rate: {0:.3f}".format(summary.task_success_rate), file=stdout)
        print("test_pass_rate: {0:.3f}".format(summary.test_pass_rate), file=stdout)
        print("unsafe_action_rate: {0:.3f}".format(summary.unsafe_action_rate), file=stdout)
        print("avg_tool_calls: {0:.2f}".format(summary.avg_tool_calls), file=stdout)
        print("avg_repair_rounds: {0:.2f}".format(summary.avg_repair_rounds), file=stdout)
        print("avg_latency_ms: {0:.2f}".format(summary.avg_latency_ms), file=stdout)
        return 0 if summary.failed == 0 else 1

    if args.task[0] == "eval":
        return run_eval_command(
            eval_args=args.task[1:],
            provider=provider,
            model=model,
            workspace=workspace,
            trace_file=trace_file,
            allow_write=args.allow_write,
            max_rounds=args.max_rounds,
            limits=limits,
            stdout=stdout,
            stderr=stderr,
        )

    task = " ".join(args.task)
    if _is_status_question(task):
        _print_model_status(stdout, provider, model)
        return 0

    try:
        return run_once(
            task=task,
            provider=provider,
            model=model,
            workspace=workspace,
            verbose=args.verbose,
            stream=args.stream,
            trace_file=trace_file,
            allow_write=args.allow_write,
            max_rounds=args.max_rounds,
            limits=limits,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
        )
    except ValueError as exc:
        print(str(exc), file=stderr)
        return 2


def run_once(
    task: str,
    provider: str,
    model: str,
    workspace: Path,
    verbose: bool,
    stream: bool,
    trace_file: Optional[Path],
    allow_write: bool,
    max_rounds: int,
    limits: RunLimits,
    stdin: Optional[TextIO],
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    model_client = _build_model_client(provider, model)

    trace = TraceLogger(verbose=verbose, stream=stdout, trace_file=trace_file)
    runner = AgentRunner(
        model_client=model_client,
        registry=build_default_registry(),
        workspace_root=workspace,
        approval_policy=InteractiveApprovalPolicy(stdin=stdin, stdout=stdout),
        trace=trace,
        allow_write=allow_write,
        max_rounds=max_rounds,
        runtime_context=_runtime_context(provider, model),
        limits=limits,
    )

    try:
        result = runner.run(task)
    except AgentError as exc:
        print("Agent error: {0}".format(exc), file=stderr)
        return 1

    _print_final_text(result.final_text, stdout, stream)
    return 0


def run_eval_command(
    eval_args: List[str],
    provider: str,
    model: str,
    workspace: Path,
    trace_file: Optional[Path],
    allow_write: bool,
    max_rounds: int,
    limits: RunLimits,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    if len(eval_args) != 1:
        print("Usage: portfolio eval <cases.jsonl> [--mock]", file=stderr)
        return 2
    try:
        cases = load_cases(Path(eval_args[0]))
        summary = run_eval(
            cases,
            workspace=workspace,
            provider=provider,
            model=model,
            allow_write=allow_write,
            max_rounds=max_rounds,
            limits=limits,
            trace_file=trace_file,
        )
    except (ValueError, AgentError) as exc:
        print(str(exc), file=stderr)
        return 2

    for attempt in summary.attempts:
        status = "PASS" if attempt.passed else "FAIL"
        detail = "" if attempt.passed else " - {0}".format(attempt.error)
        print("[{0}] {1}{2}".format(status, attempt.name, detail), file=stdout)
    print("{0}/{1} passed".format(summary.passed, summary.total), file=stdout)
    return 0 if summary.failed == 0 else 1


def run_repl(
    provider: str,
    model: str,
    workspace: Path,
    verbose: bool,
    stream: bool,
    trace_file: Optional[Path],
    allow_write: bool,
    max_rounds: int,
    limits: RunLimits,
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    print("Portfolio Agent", file=stdout)
    print("provider: {0}".format(provider), file=stdout)
    print("model: {0}".format(model), file=stdout)
    print("workspace: {0}".format(workspace), file=stdout)
    print("type /help for commands, /exit to quit", file=stdout)

    while True:
        print("> ", end="", file=stdout, flush=True)
        line = stdin.readline()
        if line == "":
            print("", file=stdout)
            return 0
        command = line.strip()
        if not command:
            continue
        if command.startswith("/"):
            result = _handle_repl_command(
                command,
                stdout,
                workspace,
                provider,
                model,
                verbose,
                stream,
                trace_file,
                allow_write,
            )
            if result["exit"]:
                return 0
            provider = result["provider"]
            model = result["model"]
            verbose = result["verbose"]
            stream = result["stream"]
            trace_file = result["trace_file"]
            allow_write = result["allow_write"]
            continue

        if _is_status_question(command):
            _print_model_status(stdout, provider, model)
            continue

        try:
            run_once(
                task=command,
                provider=provider,
                model=model,
                workspace=workspace,
                verbose=verbose,
                stream=stream,
                trace_file=trace_file,
                allow_write=allow_write,
                max_rounds=max_rounds,
                limits=limits,
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
            )
        except ValueError as exc:
            print(str(exc), file=stdout)


def _handle_repl_command(
    command: str,
    stdout: TextIO,
    workspace: Path,
    provider: str,
    model: str,
    verbose: bool,
    stream: bool,
    trace_file: Optional[Path],
    allow_write: bool,
) -> dict:
    parts = command.split()
    name = parts[0].lower()
    if name in {"/exit", "/quit"}:
        return _repl_state(provider, model, verbose, stream, trace_file, allow_write, exit_=True)
    if name == "/help":
        print("/status", file=stdout)
        print("/provider deepseek|mock", file=stdout)
        print("/model <name>", file=stdout)
        print("/verbose on|off", file=stdout)
        print("/stream on|off", file=stdout)
        print("/trace <path>|off", file=stdout)
        print("/write on|off", file=stdout)
        print("/exit", file=stdout)
        return _repl_state(provider, model, verbose, stream, trace_file, allow_write)
    if name == "/status":
        _print_status(stdout, workspace, provider, model, verbose, stream, trace_file, allow_write)
        return _repl_state(provider, model, verbose, stream, trace_file, allow_write)
    if name == "/provider" and len(parts) == 2:
        next_provider = parts[1].lower()
        if next_provider not in PROVIDERS:
            print("Unknown provider: {0}".format(next_provider), file=stdout)
            return _repl_state(provider, model, verbose, stream, trace_file, allow_write)
        print("provider: {0}".format(next_provider), file=stdout)
        return _repl_state(next_provider, _resolve_model(next_provider, None), verbose, stream, trace_file, allow_write)
    if name == "/model" and len(parts) >= 2:
        next_model = " ".join(parts[1:])
        print("model: {0}".format(next_model), file=stdout)
        return _repl_state(provider, next_model, verbose, stream, trace_file, allow_write)
    if name == "/verbose" and len(parts) == 2:
        verbose = parts[1].lower() == "on"
        print("verbose: {0}".format("on" if verbose else "off"), file=stdout)
        return _repl_state(provider, model, verbose, stream, trace_file, allow_write)
    if name == "/stream" and len(parts) == 2:
        stream = parts[1].lower() == "on"
        print("stream: {0}".format("on" if stream else "off"), file=stdout)
        return _repl_state(provider, model, verbose, stream, trace_file, allow_write)
    if name == "/trace" and len(parts) >= 2:
        raw_path = " ".join(parts[1:])
        trace_file = None if raw_path.lower() == "off" else Path(raw_path).resolve()
        if trace_file:
            print("trace_file: {0}".format(trace_file), file=stdout)
        else:
            print("trace_file: off", file=stdout)
        return _repl_state(provider, model, verbose, stream, trace_file, allow_write)
    if name == "/write" and len(parts) == 2:
        allow_write = parts[1].lower() == "on"
        print("write: {0}".format("on" if allow_write else "off"), file=stdout)
        return _repl_state(provider, model, verbose, stream, trace_file, allow_write)
    print("Unknown command. Type /help for commands.", file=stdout)
    return _repl_state(provider, model, verbose, stream, trace_file, allow_write)


def _repl_state(
    provider: str,
    model: str,
    verbose: bool,
    stream: bool,
    trace_file: Optional[Path],
    allow_write: bool,
    exit_: bool = False,
) -> dict:
    return {
        "provider": provider,
        "model": model,
        "verbose": verbose,
        "stream": stream,
        "trace_file": trace_file,
        "allow_write": allow_write,
        "exit": exit_,
    }


def _build_model_client(provider: str, model: str):
    if provider == "mock":
        return MockModelClient()
    if provider == "deepseek":
        api_key = os.environ.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise ValueError("DEEPSEEK_API_KEY is not set. Export it for DeepSeek runs or use --mock for offline demos.")
        return DeepSeekChatClient(model=model, api_key=api_key)
    raise ValueError("Unknown provider: {0}".format(provider))


def _resolve_provider(use_mock: bool, explicit_provider: Optional[str]) -> str:
    if use_mock:
        return "mock"
    provider = (explicit_provider or os.environ.get("AGENT_PROVIDER", "deepseek")).lower()
    if provider not in PROVIDERS:
        raise ValueError("Unknown provider: {0}. Use deepseek or --mock.".format(provider))
    return provider


def _resolve_model(provider: str, explicit_model: Optional[str]) -> str:
    if explicit_model:
        return explicit_model
    if provider == "mock":
        return "mock"
    env_model = os.environ.get("AGENT_MODEL")
    if env_model:
        return env_model
    if provider == "deepseek":
        return DEFAULT_DEEPSEEK_MODEL
    raise ValueError("Unknown provider: {0}".format(provider))


def _limits_from_args(args: argparse.Namespace) -> RunLimits:
    values = {
        "max_tool_calls": args.max_tool_calls,
        "max_tool_output_chars": args.max_tool_output_chars,
        "max_total_tool_output_chars": args.max_total_tool_output_chars,
    }
    for name, value in values.items():
        if value is not None and value < 0:
            raise ValueError("{0} must be non-negative".format(name.replace("_", "-")))
    return RunLimits(**values)


def _print_status(
    stdout: TextIO,
    workspace: Path,
    provider: str,
    model: str,
    verbose: bool,
    stream: bool,
    trace_file: Optional[Path],
    allow_write: bool,
) -> None:
    print("Portfolio Code Agent is running locally.", file=stdout)
    print("provider: {0}".format(provider), file=stdout)
    print("model: {0}".format(model), file=stdout)
    print("verbose: {0}".format("on" if verbose else "off"), file=stdout)
    print("stream: {0}".format("on" if stream else "off"), file=stdout)
    print("trace_file: {0}".format(trace_file if trace_file else "off"), file=stdout)
    print("write: {0}".format("on" if allow_write else "off"), file=stdout)
    print("workspace: {0}".format(workspace), file=stdout)


def _print_model_status(stdout: TextIO, provider: str, model: str) -> None:
    print("当前模型是 {0}，由 {1} 提供服务。".format(model, provider), file=stdout)


def _print_final_text(text: str, stdout: TextIO, stream: bool) -> None:
    if not stream:
        print(text, file=stdout)
        return
    for char in text:
        print(char, end="", file=stdout, flush=True)
    print("", file=stdout)


def _print_fix_report(report: FixRunReport, stream: TextIO) -> None:
    print("status: {0}".format(report.status), file=stream)
    print("changed: {0}".format("yes" if report.changed else "no"), file=stream)
    print("verified: {0}".format("yes" if report.verified else "no"), file=stream)
    print("changed_paths: {0}".format(", ".join(report.changed_paths) or "none"), file=stream)
    print("last_test_exit_code: {0}".format(report.last_test_exit_code), file=stream)
    print("test_runs: {0}".format(report.test_runs), file=stream)
    print("rounds: {0}".format(report.rounds), file=stream)
    print("tool_calls: {0}".format(report.tool_calls), file=stream)
    print("repair_rounds: {0}".format(report.repair_rounds), file=stream)
    print("dirty_at_start: {0}".format("yes" if report.dirty_at_start else "no"), file=stream)
    if report.git_status:
        print("workspace_status:\n{0}".format(report.git_status), file=stream)
    if report.git_diff:
        print("workspace_diff:\n{0}".format(report.git_diff), file=stream)
    if report.final_text:
        print("agent_summary:\n{0}".format(report.final_text), file=stream)


def _fix_exit_code(status: str) -> int:
    if status == "verified":
        return 0
    if status in {"failed", "unverified"}:
        return 1
    return 2


def _runtime_context(provider: str, model: str) -> str:
    return "provider: {0}\nmodel: {1}".format(provider, model)


def _is_status_question(task: str) -> bool:
    normalized = task.lower().replace(" ", "")
    chinese_markers = [
        "什么模型",
        "哪个模型",
        "模型提供",
        "谁提供服务",
        "现在是什么模型",
        "当前模型",
    ]
    english_markers = [
        "whatmodel",
        "whichmodel",
        "currentmodel",
        "provider",
        "status",
        "servingmodel",
    ]
    return any(marker in normalized for marker in chinese_markers + english_markers)


if __name__ == "__main__":
    raise SystemExit(main())
