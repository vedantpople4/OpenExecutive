"""Adapter satisfying openexec.orchestrator.Orchestrator's duck-typed
event-store contract (any object with .append(event) -> str, see
Orchestrator.set_event_store) -- fans each event out to DynamoDB persistence
and the live SSE pub/sub, instead of openexec's own disk-writing EventStore.

The two destinations need two different shapes for the same event:
- Persisted (backend/app/repositories/events.py): nested {..., payload: {...}}
  -- app/routers/events.py's to_wire_event() flattens payload on replay.
- Live-tailed (app/services/event_bus.py): must already be flat -- the SSE
  live-tail branch yields the dict as-is, with no to_wire_event() transform.
"""

from __future__ import annotations

import asyncio
import dataclasses
import time
from datetime import datetime
from typing import Any

from app.repositories import events as events_repo
from app.services import event_bus


# Live model output, sent at most this often. Each message replaces the last, so a
# client that connects late or misses one is still right. Thinking runs long and only
# its end is worth showing; the answer is JSON, unreadable without its beginning.
_OUTPUT_INTERVAL_SECONDS = 0.3
_THINKING_MAX_CHARS = 1500


class BackendEventSink:
    def __init__(self, run_id: str, loop: asyncio.AbstractEventLoop | None) -> None:
        self._run_id = run_id
        self._loop = loop
        self._speaking = ""
        self._output_stage = ""
        self._output_sent_at = 0.0

    def publish_output(self, stage: str, text: str) -> None:
        """Show the model's reply as it is written. Live only, never stored: the
        finished report is what history keeps."""
        now = time.monotonic()
        if stage == self._output_stage and now - self._output_sent_at < _OUTPUT_INTERVAL_SECONDS:
            return
        self._output_stage = stage
        self._output_sent_at = now
        self._publish({
            "type": "agent_output",
            "aggregate_id": self._run_id,
            "agent_name": self._speaking,
            "stage": stage,
            "text": text[-_THINKING_MAX_CHARS:] if stage == "thinking" else text,
        })

    def _publish(self, event: dict[str, Any]) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(event_bus.publish, self._run_id, event)

    def append(self, event: Any) -> str:
        data = dataclasses.asdict(event)
        event_id: str = data.pop("event_id")
        timestamp = data.pop("timestamp")
        data.pop("aggregate_id", None)
        event_type = data.pop("event_type")

        timestamp_str = timestamp.isoformat() if isinstance(timestamp, datetime) else str(timestamp)
        type_str = event_type.value if hasattr(event_type, "value") else str(event_type)

        if type_str == "agent_speaking":
            self._speaking = data["agent_name"]
            self._output_stage = ""

        events_repo.append_event(
            self._run_id,
            sk=f"{timestamp_str}#{event_id}",
            event={
                "event_id": event_id,
                "timestamp": timestamp_str,
                "type": type_str,
                "payload": data,
            },
        )

        self._publish({
            "event_id": event_id,
            "timestamp": timestamp_str,
            "aggregate_id": self._run_id,
            "type": type_str,
            **data,
        })

        return event_id
