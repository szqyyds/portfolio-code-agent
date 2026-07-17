from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Protocol, TextIO
import sys


@dataclass(frozen=True)
class WriteRequest:
    path: Path
    content: str
    overwrite: bool


class ApprovalPolicy:
    def approve_write(self, request: WriteRequest) -> bool:
        raise NotImplementedError


class StaticApprovalPolicy(ApprovalPolicy):
    def __init__(self, approve: bool) -> None:
        self.approve = approve

    def approve_write(self, request: WriteRequest) -> bool:
        return self.approve


class InteractiveApprovalPolicy(ApprovalPolicy):
    def __init__(self, stdin: TextIO = None, stdout: TextIO = None) -> None:
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout

    def approve_write(self, request: WriteRequest) -> bool:
        action = "overwrite" if request.overwrite else "write"
        print("", file=self.stdout)
        print("Write approval required", file=self.stdout)
        print("path: {0}".format(request.path), file=self.stdout)
        print("action: {0}".format(action), file=self.stdout)
        print("bytes: {0}".format(len(request.content.encode("utf-8"))), file=self.stdout)
        print("Approve? [y/N]: ", end="", file=self.stdout, flush=True)
        answer = self.stdin.readline().strip().lower()
        return answer in {"y", "yes"}


@dataclass(frozen=True)
class PlanRequest:
    summary: str
    paths: List[str]
    test_summary: str


@dataclass(frozen=True)
class TestRequest:
    __test__ = False

    argv: List[str]
    workspace: Path


class FixApprovalPolicy(Protocol):
    def approve_plan(self, request: PlanRequest) -> bool:
        ...

    def approve_test(self, request: TestRequest) -> bool:
        ...

    def approve_dirty_workspace(self, status_lines: List[str]) -> bool:
        ...


@dataclass
class StaticFixApprovalPolicy:
    plan: bool = True
    test: bool = True
    dirty_workspace: bool = False

    def approve_plan(self, request: PlanRequest) -> bool:
        return self.plan

    def approve_test(self, request: TestRequest) -> bool:
        return self.test

    def approve_dirty_workspace(self, status_lines: List[str]) -> bool:
        return self.dirty_workspace


class InteractiveFixApprovalPolicy:
    def __init__(self, stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None) -> None:
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout

    def _confirm(self, prompt: str) -> bool:
        print(prompt, file=self.stdout)
        print("Approve? [y/N] ", end="", file=self.stdout, flush=True)
        return self.stdin.readline().strip().lower() in {"y", "yes"}

    def approve_plan(self, request: PlanRequest) -> bool:
        paths = "\n".join("  - {0}".format(path) for path in request.paths)
        return self._confirm(
            "Plan: {0}\nFiles:\n{1}\nTests: {2}".format(request.summary, paths, request.test_summary)
        )

    def approve_test(self, request: TestRequest) -> bool:
        return self._confirm("Run test command in {0}:\n  {1}".format(request.workspace, request.argv))

    def approve_dirty_workspace(self, status_lines: List[str]) -> bool:
        return self._confirm("Workspace already has changes:\n{0}".format("\n".join(status_lines)))
