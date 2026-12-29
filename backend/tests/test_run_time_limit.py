"""A run that reaches its time limit fails, and the next run in the queue starts.
These tests run the real engine on a false clock and replace only the model."""

import json
import threading
import time
from types import SimpleNamespace

import pytest
from openexec import cancellation
from openexec.ai.ollama_provider import OllamaProvider

from app.repositories import decisions as repo
from app.repositories import events as events_repo
from app.services import orchestration
from tests.conftest import TEST_USER_ID

SLOW = "Should we buy the slow company?"
NEXT = "Should we hire?"


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(seconds=0.0)
    monkeypatch.setattr(cancellation, "time", SimpleNamespace(monotonic=lambda: now.seconds))
    monkeypatch.setenv("OPENEXEC_MAX_RUN_MINUTES", "20")
    return now


def _start(prompt):
    run_id = repo.create_decision(prompt, ["ceo", "cfo"], False, None, TEST_USER_ID)
    worker = threading.Thread(
        target=orchestration.run_deliberation, args=(run_id, prompt, ["ceo", "cfo"], False)
    )
    worker.start()
    return run_id, worker


def _ends(run_id):
    return [e["type"] for e in events_repo.list_events(run_id)
            if e["type"] in {"synthesis_completed", "error_occurred"}]


def test_a_run_that_reaches_the_limit_fails_and_the_next_run_starts(
    client, monkeypatch, fresh_agents, clock
):
    calls = {SLOW: 0, NEXT: 0}
    next_is_in_the_queue = threading.Event()

    def complete(self, prompt, **kwargs):
        question = SLOW if SLOW in prompt else NEXT
        calls[question] += 1
        if question == SLOW:
            assert next_is_in_the_queue.wait(10)
            clock.seconds += 11 * 60
        return json.dumps({"title": "Go"})

    monkeypatch.setattr(OllamaProvider, "complete", complete)

    slow_id, slow_worker = _start(SLOW)
    next_id, next_worker = _start(NEXT)
    for _ in range(1000):
        if len(orchestration.held_run_ids()) == 2:
            break
        time.sleep(0.005)
    assert len(orchestration.held_run_ids()) == 2
    assert repo.get_decision(next_id)["status"] == "running"
    next_is_in_the_queue.set()
    slow_worker.join(10)
    next_worker.join(10)

    slow = repo.get_decision(slow_id)
    assert slow["status"] == "error"
    assert "time limit" in slow["error_message"]
    assert "slow company" not in slow["error_message"]
    assert _ends(slow_id) == ["error_occurred"]
    assert calls[SLOW] == 2

    # The time in the queue does not count.
    assert repo.get_decision(next_id)["status"] == "completed"
    assert _ends(next_id) == ["synthesis_completed"]


def test_a_stopped_run_stays_stopped_at_the_limit(client, monkeypatch, fresh_agents, clock):
    def stop_and_wait(self, prompt, **kwargs):
        [run] = client.get("/decisions").json()["items"]
        client.post(f"/decisions/{run['runId']}/stop")
        clock.seconds += 21 * 60
        return json.dumps({"title": "Go"})

    monkeypatch.setattr(OllamaProvider, "complete", stop_and_wait)

    run_id, worker = _start(SLOW)
    worker.join(10)

    assert repo.get_decision(run_id)["status"] == "stopped"
    assert "error_occurred" not in _ends(run_id)
