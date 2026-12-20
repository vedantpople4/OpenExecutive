"""Keeps 'running' honest across process deaths.

A deliberation runs in a thread inside the API process, so a restart, deploy
or crash kills it without any status write, and its row would otherwise say
'running' forever. Every API process heartbeats the runs it holds (queued
behind the run lock or executing); any process's sweep fails the runs whose
heartbeat stopped.

Startup alone cannot decide this. complete_decision and fail_decision refuse
to overwrite a terminal status, so failing a run some other live process
still holds -- a laptop pointed at the production database, say -- would
throw its result away when it finished. The heartbeat is what tells a dead
holder from a live one.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from openexec.events import ErrorOccurred

from app.repositories import decisions as decisions_repo
from app.services import orchestration
from app.services.orchestration_events import BackendEventSink

logger = logging.getLogger(__name__)

HEARTBEAT_SECONDS = 30
# Six missed beats, so a slow database round trip or two never fails a live run.
STALE_AFTER_SECONDS = 180

INTERRUPTED_MESSAGE = (
    "Interrupted: the server stopped while this deliberation was running. "
    "Start it again to retry."
)


def tick(loop: Any) -> list[str]:
    """Heartbeat this process's runs, then fail the abandoned ones."""
    decisions_repo.touch_running(orchestration.held_run_ids())
    swept = decisions_repo.fail_abandoned(STALE_AFTER_SECONDS, INTERRUPTED_MESSAGE)
    for run_id in swept:
        # The same event a real failure emits: the transcript shows it, and a
        # client tailing the stream gets a terminal event instead of waiting.
        BackendEventSink(run_id, loop).append(
            ErrorOccurred(
                event_id=str(uuid.uuid4()),
                aggregate_id=run_id,
                error_message=INTERRUPTED_MESSAGE,
                phase="interrupted",
            )
        )
    if swept:
        logger.warning("Failed %d abandoned run(s): %s", len(swept), ", ".join(swept))
    return swept


async def keep_alive(interval_seconds: float = HEARTBEAT_SECONDS) -> None:
    loop = asyncio.get_running_loop()
    while True:
        try:
            await asyncio.to_thread(tick, loop)
        except Exception:
            # A dead heartbeat would let another process's sweep fail this
            # process's live runs, so one bad tick must not end the loop.
            logger.exception("Run liveness tick failed; retrying next interval")
        await asyncio.sleep(interval_seconds)
