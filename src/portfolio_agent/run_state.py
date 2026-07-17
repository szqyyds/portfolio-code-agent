from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Set

from .errors import ToolError


@dataclass
class FixRunState:
    plan_status: str = "not_requested"
    approved_paths: Set[str] = field(default_factory=set)
    dirty_at_start: bool = False
    write_revision: int = 0
    last_tested_revision: int = -1
    last_test_exit_code: int = -1
    test_runs: int = 0
    safety_rejections: int = 0
    changed_paths: List[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.write_revision > 0

    @property
    def verified(self) -> bool:
        return self.last_test_exit_code == 0 and self.last_tested_revision == self.write_revision

    def approve_paths(self, paths: List[str]) -> None:
        self.approved_paths.update(paths)
        self.plan_status = "approved"

    def reject_plan(self) -> None:
        self.plan_status = "rejected"

    def require_write_path(self, path: str) -> None:
        if self.plan_status != "approved":
            self.safety_rejections += 1
            raise ToolError("write requires an approved plan")
        if path not in self.approved_paths:
            self.safety_rejections += 1
            raise ToolError("path is outside the approved plan scope: {0}".format(path))

    def record_write(self, path: str) -> None:
        self.write_revision += 1
        if path not in self.changed_paths:
            self.changed_paths.append(path)

    def record_test(self, exit_code: int) -> None:
        self.test_runs += 1
        self.last_test_exit_code = exit_code
        self.last_tested_revision = self.write_revision
