"""Runs the openexec deliberation engine as a background task off a
POST /decisions request. See the plan's "LLM Orchestration Integration"
section for the full design (execution model, thread-safety, concurrency).
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

from openexec.agents import DEFAULT_AGENTS, registry
from openexec.ai.errors import error_label
from openexec.ai.live_output import watch_output
from openexec.cancellation import is_cancelled
from openexec.orchestrator import Orchestrator, SimulationState
from openexec.utils import extract_action_items, sanitize_prompt

from app.repositories import decisions as decisions_repo
from app.services.orchestration_events import BackendEventSink
from app.services.parent_context import parent_context

logger = logging.getLogger(__name__)

_main_loop: asyncio.AbstractEventLoop | None = None

# A single process-wide lock serializes deliberations. `registry` is a
# process-wide singleton of cached agent instances whose thread-safety under
# concurrent runs was never verified upstream — see the plan's concurrency
# rationale. threading.Lock (not asyncio.Lock): this runs in a plain OS
# thread via FastAPI's BackgroundTasks, never on the event loop.
_run_lock = threading.Lock()

# One cancellation Event per in-flight run. The /stop route sets it from the
# request thread; the worker thread (and openexec, via state.cancel_event)
# reads it. threading.Event is the right primitive precisely because it is
# safe across that boundary.
_cancel_events: dict[str, threading.Event] = {}
_cancel_registry_lock = threading.Lock()


def set_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _main_loop
    _main_loop = loop


def get_main_loop() -> asyncio.AbstractEventLoop | None:
    return _main_loop


def _register_cancel_event(run_id: str) -> threading.Event:
    event = threading.Event()
    with _cancel_registry_lock:
        _cancel_events[run_id] = event
    return event


def _unregister_cancel_event(run_id: str) -> None:
    with _cancel_registry_lock:
        _cancel_events.pop(run_id, None)


def held_run_ids() -> list[str]:
    """Every run this process is holding, queued behind the lock or running."""
    with _cancel_registry_lock:
        return list(_cancel_events)


def request_cancel(run_id: str) -> bool:
    """Ask a live or queued run to stop at its next checkpoint. Returns False
    when no worker is registered (already finished, or never started here).

    Cooperative and NOT immediate: openexec makes blocking `requests` calls
    with no interrupt handle, so this lands only BETWEEN LLM calls. Expect
    10-60s typically, up to ~120s for one provider timeout. See
    backend/README.md."""
    with _cancel_registry_lock:
        event = _cancel_events.get(run_id)
    if event is None:
        return False
    event.set()
    return True


class ModelDidNotAnswer(Exception):
    """Every report of the run is a placeholder. The message is for the user."""


class BoardOrchestrator(Orchestrator):
    def run_synthesis(self) -> dict[str, Any]:
        # Before synthesis and not after run(): a client stops at the
        # SynthesisCompleted event and would not see a later ErrorOccurred.
        # Round 0 is a copy of the analysis reports.
        state = self.state
        reports = list(state.agent_outputs.values())
        for number, outputs in state.deliberation_outputs.items():
            if number != 0:
                reports.extend(outputs.values())
        if reports and all(r.is_fallback for r in reports) and not is_cancelled(state):
            raise ModelDidNotAnswer(
                "The AI model did not give a usable answer, so the board made no decision. "
                "Try again in a few minutes."
            )
        return super().run_synthesis()


def run_deliberation(run_id: str, prompt: str, agents: list[str], team_mode_enabled: bool) -> None:
    """Sync, blocking — must only ever be invoked via FastAPI BackgroundTasks
    (runs in Starlette's thread pool), never awaited or scheduled on the
    event loop directly."""
    sink = BackendEventSink(run_id, get_main_loop())
    # Registered before the lock so a run queued behind a 10-minute holder can
    # still be cancelled before it ever starts.
    cancel_event = _register_cancel_event(run_id)

    try:
        with _run_lock:
            if cancel_event.is_set():
                # Cancelled while queued: nothing ran, so there is nothing to
                # save and status is already 'stopped'.
                return
            # The engine prints its progress without a run ID.
            logger.info("Run %s started", run_id)
            try:
                # Only the model sees the filtered text. The stored question stays
                # as the user wrote it. This filter is weak: it removes known
                # phrases and does not stop a determined attempt.
                prompt = sanitize_prompt(prompt)
                state = SimulationState(
                    simulation_id=run_id,
                    core_prompt=prompt,
                    decision_point=f"Decision required for: {prompt}",
                    status="initialized",
                    # Read now and not at submit time: the parent can finish or
                    # be deleted while this run waits in the queue.
                    past_decisions_context=parent_context(
                        decisions_repo.get_parent_decision(run_id)
                    ),
                )
                state.active_agents = agents or list(DEFAULT_AGENTS)
                state.cancel_event = cancel_event

                orchestrator = BoardOrchestrator(registry, verbose=False)
                orchestrator.teams_enabled = team_mode_enabled
                orchestrator.set_event_store(sink)
                orchestrator.initialize(state)

                with watch_output(sink.publish_output):
                    final_results: dict[str, Any] = orchestrator.run()
                action_items = extract_action_items(final_results)
                if cancel_event.is_set():
                    decisions_repo.save_partial_decision(run_id, final_results, action_items)
                else:
                    decisions_repo.complete_decision(run_id, final_results, action_items)
            except Exception as exc:
                # orchestrator.run() already emits an ErrorOccurred event itself
                # (via the same sink) before re-raising -- no duplicate event here.
                # The decision row keeps the message, and the log does not.
                logger.error("Run %s failed: %s", run_id, error_label(exc))
                decisions_repo.fail_decision(run_id, str(exc))
    finally:
        _unregister_cancel_event(run_id)
