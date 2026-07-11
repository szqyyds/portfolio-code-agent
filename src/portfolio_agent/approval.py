from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TextIO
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
