from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
import os
import signal
import subprocess
import threading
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


class _BoundedTail:
    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max(0, max_bytes)
        self.total_bytes = 0
        self.data = bytearray()

    def feed(self, chunk: bytes) -> None:
        self.total_bytes += len(chunk)
        if self.max_bytes == 0:
            return
        if len(chunk) >= self.max_bytes:
            self.data = bytearray(chunk[-self.max_bytes :])
            return
        self.data.extend(chunk)
        overflow = len(self.data) - self.max_bytes
        if overflow > 0:
            del self.data[:overflow]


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
        tail = _BoundedTail(self.max_output_bytes)
        try:
            process = subprocess.Popen(
                argv,
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                shell=False,
                start_new_session=True,
            )
        except OSError as exc:
            raise ToolError("process could not start: {0}".format(exc))
        if process.stdout is None:
            raise ToolError("process output pipe was not created")

        output_stream = process.stdout

        def collect_output() -> None:
            try:
                while True:
                    chunk = output_stream.read(8192)
                    if not chunk:
                        break
                    tail.feed(chunk)
            except (OSError, ValueError):
                pass
            finally:
                try:
                    output_stream.close()
                except OSError:
                    pass

        collector = threading.Thread(target=collect_output, daemon=True)
        collector.start()
        try:
            exit_code = process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            exit_code = None
            _signal_process_group(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                _signal_process_group(process.pid, signal.SIGKILL)
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    try:
                        output_stream.close()
                    except OSError:
                        pass
                    collector.join(timeout=1)
                    raise ToolError("process did not stop after SIGKILL") from None

        collector.join(timeout=0.1)
        if collector.is_alive():
            _signal_process_group(process.pid, signal.SIGTERM)
            collector.join(timeout=1)
        if collector.is_alive():
            _signal_process_group(process.pid, signal.SIGKILL)
            collector.join(timeout=1)
        if collector.is_alive():
            try:
                output_stream.close()
            except (OSError, ValueError):
                pass
            collector.join(timeout=1)
        if collector.is_alive():
            raise ToolError("process output collector did not stop")

        total_bytes = tail.total_bytes
        raw = bytes(tail.data)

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


def _signal_process_group(pid: int, requested_signal: int) -> None:
    try:
        os.killpg(pid, requested_signal)
    except ProcessLookupError:
        pass
