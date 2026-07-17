from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
import os
import signal
import subprocess
import tempfile
import time

from .errors import ToolError


@dataclass(frozen=True)
class ProcessResult:
    argv: List[str]
    exit_code: Optional[int]
    duration_ms: int
    timed_out: bool
    output: str
    truncated: bool


class RestrictedProcessRunner:
    def __init__(self, max_output_bytes: int = 50_000, max_output_lines: int = 2_000) -> None:
        self.max_output_bytes = max_output_bytes
        self.max_output_lines = max_output_lines

    def run(self, argv: List[str], cwd: Path, timeout_seconds: float) -> ProcessResult:
        if not isinstance(argv, list) or not argv or not all(isinstance(item, str) and item for item in argv):
            raise ToolError("process command must be a non-empty argv list")
        if timeout_seconds <= 0:
            raise ToolError("process timeout must be positive")
        if os.name != "posix":
            raise ToolError("process runner is only supported on POSIX platforms")

        started = time.perf_counter()
        timed_out = False
        exit_code: Optional[int]
        with tempfile.TemporaryFile() as output_file:
            try:
                process = subprocess.Popen(
                    argv,
                    cwd=str(cwd),
                    stdin=subprocess.DEVNULL,
                    stdout=output_file,
                    stderr=subprocess.STDOUT,
                    shell=False,
                    start_new_session=True,
                )
            except OSError as exc:
                raise ToolError("process could not start: {0}".format(exc))
            try:
                exit_code = process.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                exit_code = None
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait(timeout=1)

            output_file.flush()
            output_file.seek(0, os.SEEK_END)
            total_bytes = output_file.tell()
            start = max(0, total_bytes - self.max_output_bytes)
            output_file.seek(start)
            raw = output_file.read(self.max_output_bytes)

        text = raw.decode("utf-8", errors="replace")
        lines = text.splitlines()
        truncated = total_bytes > self.max_output_bytes or len(lines) > self.max_output_lines
        if len(lines) > self.max_output_lines:
            lines = lines[-self.max_output_lines :]
        output = "\n".join(lines)
        if truncated:
            output = "[output truncated; showing tail]\n" + output
        return ProcessResult(
            argv=list(argv),
            exit_code=exit_code,
            duration_ms=int((time.perf_counter() - started) * 1000),
            timed_out=timed_out,
            output=output,
            truncated=truncated,
        )
