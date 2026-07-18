"""Reproducible benchmark execution and stable comparison artifacts."""

import csv
import json
import random
import re
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Optional, Sequence, Tuple

from .agent import NUCRouterAgent
from .datasets import load_cases
from .metrics import MetricsReport, evaluate
from .policies import DecisionPolicy
from .registry import build_default_registry
from .trace import JsonlTraceWriter


REPORT_VERSION = "1.0"


@dataclass(frozen=True)
class BenchmarkConfig:
    dataset_path: Path
    policy: DecisionPolicy
    provider: str
    model: str
    seed: int
    run_dir: Path
    limit: Optional[int] = None


@dataclass(frozen=True)
class BenchmarkReport:
    run_id: str
    dataset_id: str
    dataset_path: Path
    policy: str
    provider: str
    model: str
    seed: int
    limit: Optional[int]
    trace_path: Path
    report_path: Path
    metrics: MetricsReport


@dataclass(frozen=True)
class ComparisonRow:
    dataset_id: str
    policy: str
    provider: str
    model: str
    seed: int
    sample_count: int
    action_accuracy: float
    macro_f1: float
    unnecessary_call_rate: float
    missed_call_rate: float
    tool_hallucination_rate: float
    tool_selection_accuracy: float
    task_success_rate: float
    avg_schema_tokens: float
    avg_input_tokens: float
    avg_output_tokens: float
    avg_decision_latency_ms: float
    avg_tool_latency_ms: float
    avg_total_latency_ms: float


COMPARISON_COLUMNS = tuple(field.name for field in fields(ComparisonRow))


@dataclass(frozen=True)
class ComparisonReport:
    rows: Tuple[ComparisonRow, ...]
    columns: Tuple[str, ...]
    csv_path: Path
    markdown_path: Path


def run_benchmark(config: BenchmarkConfig) -> BenchmarkReport:
    _validate_config(config)
    cases = load_cases(config.dataset_path)
    random.Random(config.seed).shuffle(cases)
    if config.limit is not None:
        cases = cases[: config.limit]

    dataset_id = _dataset_id(config.dataset_path)
    run_id = _run_id(config, dataset_id)
    run_dir = Path(config.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    trace_path = run_dir / (run_id + ".traces.jsonl")
    report_path = run_dir / (run_id + ".report.json")
    trace_path.write_text("", encoding="utf-8")

    agent = NUCRouterAgent(build_default_registry(), config.policy)
    traces = []
    writer = JsonlTraceWriter(trace_path)
    for case in cases:
        trace = agent.run(case.id, case.query, dataset_id=dataset_id)
        trace = _fix_trace_metadata(trace, config)
        writer.append(trace)
        traces.append(trace)

    report = BenchmarkReport(
        run_id=run_id,
        dataset_id=dataset_id,
        dataset_path=Path(config.dataset_path),
        policy=config.policy.name,
        provider=config.provider,
        model=config.model,
        seed=config.seed,
        limit=config.limit,
        trace_path=trace_path,
        report_path=report_path,
        metrics=evaluate(cases, traces),
    )
    _write_benchmark_report(report)
    return report


def compare_reports(
    paths: Sequence[Path], output: Optional[Path] = None
) -> ComparisonReport:
    report_paths = [Path(path) for path in paths]
    if not report_paths:
        raise ValueError("at least one benchmark report is required")
    rows = sorted(
        (_comparison_row(path) for path in report_paths),
        key=lambda row: row.policy,
    )
    policies = [row.policy for row in rows]
    if len(set(policies)) != len(policies):
        raise ValueError("comparison requires one report per policy")

    prefix = Path(output) if output is not None else report_paths[0].parent / "comparison"
    if prefix.suffix in (".csv", ".md"):
        prefix = prefix.with_suffix("")
    prefix.parent.mkdir(parents=True, exist_ok=True)
    csv_path = prefix.with_suffix(".csv")
    markdown_path = prefix.with_suffix(".md")
    _write_csv(csv_path, rows)
    _write_markdown(markdown_path, rows)
    return ComparisonReport(
        rows=tuple(rows),
        columns=COMPARISON_COLUMNS,
        csv_path=csv_path,
        markdown_path=markdown_path,
    )


def _validate_config(config: BenchmarkConfig) -> None:
    if isinstance(config.seed, bool) or not isinstance(config.seed, int):
        raise ValueError("seed must be an integer")
    if config.limit is not None and (
        isinstance(config.limit, bool)
        or not isinstance(config.limit, int)
        or config.limit < 0
    ):
        raise ValueError("limit must be a non-negative integer")
    for name, value in (
        ("provider", config.provider),
        ("model", config.model),
        ("policy", getattr(config.policy, "name", None)),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("{0} must be non-empty text".format(name))


def _fix_trace_metadata(trace, config: BenchmarkConfig):
    decision = replace(
        trace.decision,
        provider=config.provider,
        model=config.model,
    )
    return replace(
        trace,
        decision=decision,
        policy=config.policy.name,
        provider=config.provider,
        model=config.model,
    )


def _dataset_id(path: Path) -> str:
    path = Path(path)
    if path.parent.name:
        return path.parent.name + "-" + path.stem
    return path.stem


def _run_id(config: BenchmarkConfig, dataset_id: str) -> str:
    parts = [
        dataset_id,
        config.policy.name,
        config.provider,
        config.model,
        "seed-{0}".format(config.seed),
    ]
    if config.limit is not None:
        parts.append("limit-{0}".format(config.limit))
    return ".".join(_slug(part) for part in parts)


def _slug(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(value)).strip("-")
    return normalized or "default"


def _write_benchmark_report(report: BenchmarkReport) -> None:
    payload = {
        "report_version": REPORT_VERSION,
        "run_id": report.run_id,
        "dataset_id": report.dataset_id,
        "dataset_path": str(report.dataset_path),
        "policy": report.policy,
        "provider": report.provider,
        "model": report.model,
        "seed": report.seed,
        "limit": report.limit,
        "trace_path": str(report.trace_path),
        "metrics": asdict(report.metrics),
    }
    with report.report_path.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def _comparison_row(path: Path) -> ComparisonRow:
    with path.open("r", encoding="utf-8") as stream:
        payload = json.load(stream)
    if not isinstance(payload, dict) or payload.get("report_version") != REPORT_VERSION:
        raise ValueError("unsupported benchmark report: {0}".format(path))
    metrics_payload = payload.get("metrics")
    if not isinstance(metrics_payload, dict):
        raise ValueError("benchmark report metrics must be an object")
    try:
        metrics = MetricsReport(**metrics_payload)
        return ComparisonRow(
            dataset_id=payload["dataset_id"],
            policy=payload["policy"],
            provider=payload["provider"],
            model=payload["model"],
            seed=payload["seed"],
            **asdict(metrics)
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("invalid benchmark report: {0}".format(path)) from error


def _write_csv(path: Path, rows: Sequence[ComparisonRow]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=COMPARISON_COLUMNS, lineterminator="\n"
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))


def _write_markdown(path: Path, rows: Sequence[ComparisonRow]) -> None:
    header = "| " + " | ".join(COMPARISON_COLUMNS) + " |"
    separator = "| " + " | ".join("---" for _ in COMPARISON_COLUMNS) + " |"
    lines = [header, separator]
    for row in rows:
        values = asdict(row)
        lines.append(
            "| "
            + " | ".join(str(values[column]) for column in COMPARISON_COLUMNS)
            + " |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


__all__ = [
    "BenchmarkConfig",
    "BenchmarkReport",
    "ComparisonReport",
    "ComparisonRow",
    "compare_reports",
    "run_benchmark",
]
