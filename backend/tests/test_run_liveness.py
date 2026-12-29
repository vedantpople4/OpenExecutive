"""A run whose process died mid-deliberation must not stay 'running' forever,
and a run some live process still holds must never be failed by mistake --
including one held by a different process sharing the same database."""

import asyncio
import time

from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.repositories import decisions as decisions_repo
from app.repositories import events as events_repo
from app.services import event_bus, orchestration, run_liveness
from tests.conftest import TEST_USER_ID

STALE = run_liveness.STALE_AFTER_SECONDS


def _new_run() -> str:
    return decisions_repo.create_decision(
        "Should we open an office in Berlin?", ["ceo"], False, None, TEST_USER_ID
    )


def _age(run_id: str, seconds: int) -> None:
    with db.connection() as conn:
        conn.execute(
            "UPDATE decisions SET updated_at = now() - make_interval(secs => %s) WHERE id = %s",
            (seconds, run_id),
        )


def _set_status(run_id: str, status: str) -> None:
    with db.connection() as conn:
        conn.execute("UPDATE decisions SET status = %s WHERE id = %s", (status, run_id))


class _RecordingLoop:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def call_soon_threadsafe(self, fn, *args) -> None:
        self.calls.append((fn, args))


def test_a_run_no_process_is_holding_is_failed_as_interrupted(_reset_tables):
    run_id = _new_run()
    _age(run_id, STALE + 1)

    swept = run_liveness.tick(_RecordingLoop())

    assert swept == [run_id]
    item = decisions_repo.get_decision(run_id)
    assert item["status"] == "error"
    assert item["error_message"] == run_liveness.INTERRUPTED_MESSAGE


def test_a_recently_active_run_is_left_running(_reset_tables):
    run_id = _new_run()
    _age(run_id, STALE - 30)

    assert run_liveness.tick(_RecordingLoop()) == []
    assert decisions_repo.get_decision(run_id)["status"] == "running"


def test_a_run_this_process_holds_survives_however_old_its_row_looks(_reset_tables):
    run_id = _new_run()
    _age(run_id, STALE * 10)
    orchestration._register_cancel_event(run_id)
    try:
        assert run_liveness.tick(_RecordingLoop()) == []
        assert decisions_repo.get_decision(run_id)["status"] == "running"
    finally:
        orchestration._unregister_cancel_event(run_id)


def test_finished_runs_are_never_touched(_reset_tables):
    finished = {}
    for status in ("completed", "stopped", "error"):
        run_id = _new_run()
        _set_status(run_id, status)
        _age(run_id, STALE * 10)
        finished[run_id] = status

    assert run_liveness.tick(_RecordingLoop()) == []
    for run_id, status in finished.items():
        item = decisions_repo.get_decision(run_id)
        assert item["status"] == status
        assert item.get("error_message") is None


def test_the_interruption_is_stored_and_ends_any_live_stream(_reset_tables):
    run_id = _new_run()
    _age(run_id, STALE + 1)
    loop = _RecordingLoop()

    run_liveness.tick(loop)

    stored = events_repo.list_events(run_id)
    assert [event["type"] for event in stored] == ["error_occurred"]
    assert stored[0]["payload"]["error_message"] == run_liveness.INTERRUPTED_MESSAGE

    [(fn, (published_run_id, live_event))] = loop.calls
    assert fn is event_bus.publish
    assert published_run_id == run_id
    assert live_event["type"] == "error_occurred"
    assert live_event["error_message"] == run_liveness.INTERRUPTED_MESSAGE
    # The card shows "During <phase>", and the message tells the user enough.
    assert live_event["phase"] == ""


def test_api_startup_fails_runs_the_previous_process_abandoned(_reset_tables):
    run_id = _new_run()
    _age(run_id, STALE + 1)

    with TestClient(app):
        deadline = time.monotonic() + 5
        while decisions_repo.get_decision(run_id)["status"] == "running":
            assert time.monotonic() < deadline, "startup never swept the abandoned run"
            time.sleep(0.05)

    assert decisions_repo.get_decision(run_id)["status"] == "error"


def test_one_failed_tick_does_not_stop_the_heartbeat(_reset_tables, monkeypatch):
    ticks = []

    def flaky_tick(loop):
        ticks.append(loop)
        if len(ticks) == 1:
            raise RuntimeError("database briefly unreachable")
        return []

    monkeypatch.setattr(run_liveness, "tick", flaky_tick)

    async def run_briefly():
        task = asyncio.create_task(run_liveness.keep_alive(interval_seconds=0.01))
        await asyncio.sleep(0.2)
        task.cancel()

    asyncio.run(run_briefly())

    assert len(ticks) >= 3


def test_count_running_sees_only_running_decisions(_reset_tables):
    _new_run()
    _new_run()
    _set_status(_new_run(), "completed")

    assert decisions_repo.count_running() == 2
