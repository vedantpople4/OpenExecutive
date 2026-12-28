"""SSE stream — Section 3.4 of the plan. Replays stored events (always
testable today), then tails live events via the in-process event bus while a
decision's status is 'running' — that half stays dark until the deferred
orchestration phase actually calls event_bus.publish()."""

from __future__ import annotations

import asyncio
import json
import time
from functools import partial
from typing import Any, AsyncIterator, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.auth import get_current_user
from app.repositories import decisions as decisions_repo
from app.repositories import events as events_repo
from app.services import event_bus

router = APIRouter()

_TERMINAL_EVENT_TYPES = {"synthesis_completed", "error_occurred"}

# Longest silence allowed on a live tail before we put a byte on the wire
# anyway, and also the longest time that a stream continues after its session
# ends. Cloudflare closes a proxied connection that has been idle for 100s
# (HTTP 524) and that ceiling is fixed on every plan below Enterprise, so a
# quiet stretch -- one slow specialist LLM call between two events -- would
# otherwise kill the stream mid-deliberation. 30s leaves room to miss two
# beats and still stay under the limit. nginx alone never hit this because
# deploy/nginx.conf sets proxy_read_timeout 3600s; the proxy in front of it
# is the constraint.
_HEARTBEAT_SECONDS = 30


def to_wire_event(item: dict[str, Any]) -> dict[str, Any]:
    """Stored row (aggregate_id/sk/event_id/timestamp/type/payload) -> the
    flat shape frontend/src/api/types.ts's DeliberationEvent expects."""
    payload = item.get("payload") or {}
    return {
        "event_id": item.get("event_id", ""),
        "timestamp": item.get("timestamp", ""),
        "aggregate_id": item.get("aggregate_id", ""),
        "type": item.get("type", ""),
        **payload,
    }


async def event_stream(
    run_id: str, is_running: bool, require_session: Callable[[], object]
) -> AsyncIterator[str]:
    if not is_running:
        for item in events_repo.list_events(run_id):
            yield f"data: {json.dumps(to_wire_event(item))}\n\n"
        return

    # Subscribe before reading history, not after. An event published between
    # the two would otherwise be in neither, and if it was the terminal one the
    # client would tail a finished run forever. The overlap this creates (an
    # event both stored and queued) is dropped by event_id below.
    queue = event_bus.subscribe(run_id)
    try:
        replayed_ids = set()
        for item in events_repo.list_events(run_id):
            yield f"data: {json.dumps(to_wire_event(item))}\n\n"
            if item.get("event_id"):
                replayed_ids.add(item["event_id"])
            # is_running was read before this generator started, so the run may
            # have finished since; its last event is then history, not live.
            if item.get("type") in _TERMINAL_EVENT_TYPES:
                return

        next_check = time.monotonic() + _HEARTBEAT_SECONDS
        while True:
            try:
                # A fixed time, not a new wait for each event, so that a busy
                # stream also gets the check below.
                event = await asyncio.wait_for(
                    queue.get(), timeout=next_check - time.monotonic()
                )
            except asyncio.TimeoutError:
                try:
                    await asyncio.to_thread(require_session)
                except HTTPException:
                    # The browser sees a dropped stream, asks for the decision,
                    # and gets the 401 there.
                    return
                next_check = time.monotonic() + _HEARTBEAT_SECONDS
                # An SSE comment frame. The spec has clients discard it, so no
                # handler ever sees it, but every proxy in the path counts it
                # as traffic and resets its idle timer.
                yield ": keepalive\n\n"
                continue
            if event.get("event_id") in replayed_ids:
                continue
            yield f"data: {json.dumps(event)}\n\n"
            if event.get("type") in _TERMINAL_EVENT_TYPES:
                break
    finally:
        event_bus.unsubscribe(run_id, queue)


@router.get("/decisions/{run_id}/events")
def stream_events(
    run_id: str, request: Request, user_id: str = Depends(get_current_user)
) -> StreamingResponse:
    # The browser's EventSource cannot set an Authorization header, so this
    # route authenticates off the same cookie every other route does; nothing
    # SSE-specific about get_current_user. The dependency resolves and can
    # 401 here, before StreamingResponse is ever constructed -- a check placed
    # inside event_stream's generator body instead would run after headers
    # are already flushed and could never produce a real HTTP error status.
    decision = decisions_repo.get_owned_decision(run_id, user_id)
    if decision is None:
        raise HTTPException(status_code=404, detail=f"Decision not found: {run_id}")

    is_running = decision.get("status") == "running"
    return StreamingResponse(
        event_stream(run_id, is_running, partial(get_current_user, request)),
        media_type="text/event-stream",
    )
