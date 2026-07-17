from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, TextIO
import json
import sys
import time
import uuid

from .redaction import redact_payload


class TraceLogger:
    def __init__(
        self,
        verbose: bool = False,
        stream: Optional[TextIO] = None,
        trace_file: Optional[Path] = None,
        run_id: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
        redact: bool = True,
    ) -> None:
        self.verbose = verbose
        self.stream = stream or sys.stdout
        self.trace_file = trace_file
        self.run_id = run_id or "run_{0}".format(uuid.uuid4().hex[:12])
        self.redact = redact
        raw_context = dict(context or {})
        if self.redact:
            safe_context = redact_payload("", raw_context)
            self.__context_snapshot = json.dumps(
                safe_context,
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            )
            self.__raw_context: Dict[str, Any] = {}
        else:
            self.__context_snapshot = "{}"
            self.__raw_context = raw_context
        self._started_at = time.perf_counter()
        self.events: List[Dict[str, Any]] = []

    @property
    def context(self) -> Dict[str, Any]:
        if self.redact:
            return json.loads(self.__context_snapshot)
        return self.__raw_context

    def record(self, event_type: str, **payload: Any) -> None:
        if self.redact:
            event = self.context
            event.update(redact_payload(event_type, payload))
        else:
            event = dict(self.__raw_context)
            event.update(payload)
        event.update(
            {
                "type": event_type,
                "event": event_type,
                "run_id": self.run_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "elapsed_ms": int((time.perf_counter() - self._started_at) * 1000),
            }
        )
        self.events.append(event)
        if self.trace_file:
            self.trace_file.parent.mkdir(parents=True, exist_ok=True)
            with self.trace_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=True, default=str))
                handle.write("\n")
        if self.verbose:
            print(self._format(event), file=self.stream)

    def _format(self, event: Dict[str, Any]) -> str:
        event_type = event["type"]
        if event_type == "model_response":
            tool_calls = event.get("tool_calls") or []
            names = []
            if isinstance(tool_calls, list):
                names = [
                    call["name"]
                    for call in tool_calls
                    if isinstance(call, dict) and isinstance(call.get("name"), str)
                ]
            if names:
                names_text = ", ".join(names)
                return "[round {0}] model requested tools: {1}".format(event.get("round"), names_text)
            return "[round {0}] model answered".format(event.get("round"))
        if event_type == "tool_call":
            output = event.get("output") or {}
            status = "ok" if isinstance(output, dict) and output.get("ok") else "error"
            return "[round {0}] tool: {1} -> {2}".format(event.get("round"), event.get("name"), status)
        if event_type == "final":
            return "final answer ready"
        return event_type
