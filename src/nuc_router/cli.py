"""Command line interface for NUC-Router Lab."""

import argparse
import sys
from pathlib import Path
from typing import Optional, TextIO

from .agent import NUCRouterAgent
from .benchmark import BenchmarkConfig, compare_reports, run_benchmark
from .policies import AlwaysCallPolicy, NeverCallPolicy, PromptGatePolicy
from .providers import DeepSeekModelClient, MockModelClient, ModelConfigurationError
from .registry import build_default_registry
from .trace import JsonlTraceWriter


class CLIError(ValueError):
    """An expected command-line error suitable for concise display."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CLIError(message)


def main(
    argv=None,
    *,
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
) -> int:
    """Run the CLI and return a shell-compatible exit status."""
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    try:
        args = _build_parser().parse_args(argv)
        if args.command == "ask":
            return _ask(args, stdout)
        if args.command == "demo":
            return _demo(args, stdin or sys.stdin, stdout)
        if args.command == "benchmark":
            return _benchmark(args, stdout)
        if args.command == "compare":
            return _compare(args, stdout)
        raise CLIError("choose one of: ask, demo, benchmark, compare")
    except CLIError as error:
        print("error: {0}".format(error), file=stderr)
        return 2
    except ModelConfigurationError as error:
        print(
            "error: {0}. Set the environment variable or use --provider mock.".format(
                error
            ),
            file=stderr,
        )
        return 2
    except (OSError, ValueError) as error:
        print("error: {0}".format(error), file=stderr)
        return 1
    except SystemExit as error:
        return int(error.code) if isinstance(error.code, int) else 2


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="nuc-router", description="NUC-Router research CLI")
    commands = parser.add_subparsers(dest="command", required=True)

    ask = commands.add_parser("ask", help="route one task")
    ask.add_argument("task")
    _add_routing_options(ask)

    demo = commands.add_parser("demo", help="start an interactive routing demo")
    _add_routing_options(demo)

    benchmark = commands.add_parser("benchmark", help="run a JSONL benchmark")
    benchmark.add_argument("--dataset", type=Path, default=Path("datasets/p1/smoke.jsonl"))
    benchmark.add_argument("--output-dir", type=Path, default=Path("experiments/runs"))
    benchmark.add_argument("--seed", type=int, default=0)
    benchmark.add_argument("--limit", type=int)
    _add_routing_options(benchmark)

    compare = commands.add_parser("compare", help="compare benchmark reports")
    compare.add_argument("reports", nargs="+", type=Path)
    compare.add_argument("--output", type=Path)
    return parser


def _add_routing_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--provider", default="mock")
    parser.add_argument("--model")
    parser.add_argument(
        "--policy",
        default="prompt-gate",
        choices=("prompt-gate", "always-call", "never-call"),
    )


def _ask(args, stdout: TextIO) -> int:
    agent, provider, model = _build_agent(args.provider, args.model, args.policy)
    trace = agent.run("ask", args.task)
    _print_result(trace, stdout)
    return 0 if trace.success else 1


def _demo(args, stdin: TextIO, stdout: TextIO) -> int:
    agent, provider, model = _build_agent(args.provider, args.model, args.policy)
    trace_path = None
    print("NUC-Router demo. Use /status, /trace PATH, or /exit.", file=stdout)
    while True:
        stdout.write("> ")
        stdout.flush()
        line = stdin.readline()
        if not line:
            return 0
        task = line.strip()
        if not task:
            continue
        if task == "/exit":
            return 0
        if task == "/status":
            print("provider: {0}".format(provider), file=stdout)
            print("model: {0}".format(model), file=stdout)
            print("policy: {0}".format(args.policy), file=stdout)
            print("trace: {0}".format(trace_path or "off"), file=stdout)
            continue
        if task.startswith("/trace"):
            trace_path = _set_trace_path(task)
            print("trace: {0}".format(trace_path), file=stdout)
            continue
        if task.startswith("/"):
            print("error: unknown demo command; use /status, /trace PATH, or /exit.", file=stdout)
            continue
        trace = agent.run("demo", task)
        if trace_path is not None:
            JsonlTraceWriter(trace_path).append(trace)
        _print_result(trace, stdout)


def _benchmark(args, stdout: TextIO) -> int:
    policy, provider, model = _build_policy(args.provider, args.model, args.policy)
    report = run_benchmark(
        BenchmarkConfig(
            dataset_path=args.dataset,
            policy=policy,
            provider=provider,
            model=model,
            seed=args.seed,
            limit=args.limit,
            run_dir=args.output_dir,
        )
    )
    print("report: {0}".format(report.report_path), file=stdout)
    print("trace: {0}".format(report.trace_path), file=stdout)
    print("task_success_rate: {0:.3f}".format(report.metrics.task_success_rate), file=stdout)
    return 0


def _compare(args, stdout: TextIO) -> int:
    report = compare_reports(args.reports, args.output)
    print("csv: {0}".format(report.csv_path), file=stdout)
    print("markdown: {0}".format(report.markdown_path), file=stdout)
    return 0


def _build_agent(provider_name: str, model_name: Optional[str], policy_name: str):
    policy, provider, model = _build_policy(provider_name, model_name, policy_name)
    return NUCRouterAgent(build_default_registry(), policy), provider, model


def _build_policy(provider_name: str, model_name: Optional[str], policy_name: str):
    client = _build_client(provider_name, model_name)
    if policy_name == "prompt-gate":
        policy = PromptGatePolicy(client)
    elif policy_name == "always-call":
        policy = AlwaysCallPolicy(client)
    elif policy_name == "never-call":
        policy = NeverCallPolicy(provider=client.provider, model=client.model)
    else:
        raise CLIError("unsupported policy: {0}".format(policy_name))
    return policy, policy.provider, policy.model


def _build_client(provider_name: str, model_name: Optional[str]):
    if provider_name == "mock":
        if model_name not in (None, MockModelClient.model):
            raise CLIError(
                "mock uses model {0}; omit --model or use that value".format(
                    MockModelClient.model
                )
            )
        return MockModelClient()
    if provider_name == "deepseek":
        return DeepSeekModelClient(model=model_name or "deepseek-chat")
    raise CLIError(
        "unsupported provider {0!r}; choose mock or deepseek".format(provider_name)
    )


def _set_trace_path(command: str) -> Path:
    _, separator, raw_path = command.partition(" ")
    if not separator or not raw_path.strip():
        raise CLIError("/trace requires a path, for example: /trace runs/demo.jsonl")
    path = Path(raw_path.strip())
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _print_result(trace, stdout: TextIO) -> None:
    print("action: {0}".format(trace.decision.action.value), file=stdout)
    if trace.decision.tool_name:
        print("tool: {0}".format(trace.decision.tool_name), file=stdout)
    print("answer: {0}".format(trace.final_answer), file=stdout)


if __name__ == "__main__":
    raise SystemExit(main())
