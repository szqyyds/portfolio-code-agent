from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

from .run_state import FixRunState


@dataclass(frozen=True)
class CompletionDecision:
    allow: bool
    feedback: Optional[str] = None
    event: Optional[str] = None


class CompletionPolicy(Protocol):
    def evaluate(self, final_text: str) -> CompletionDecision:
        ...


class AllowCompletionPolicy:
    def evaluate(self, final_text: str) -> CompletionDecision:
        return CompletionDecision(allow=True)


class FixCompletionPolicy:
    def __init__(self, state: FixRunState) -> None:
        self.state = state

    def evaluate(self, final_text: str) -> CompletionDecision:
        if self.state.plan_status != "approved":
            return CompletionDecision(
                False,
                "Submit an exact plan for approval before finishing.",
                "plan_required",
            )
        if not self.state.verified:
            if self.state.test_runs == 0 or self.state.last_tested_revision != self.state.write_revision:
                return CompletionDecision(
                    False,
                    "Run the configured tests for the current revision before finishing.",
                    "verification_required",
                )
            return CompletionDecision(
                False,
                "The configured tests failed. Diagnose the output and repair within the remaining budget.",
                "tests_failed",
            )
        return CompletionDecision(True)
