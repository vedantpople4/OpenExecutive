"""The caps on starting deliberations, and the checks on what may be submitted."""

import threading

import pytest

from app import db
from app.config import RunLimits
from app.repositories import decisions as repo
from app.services import orchestration

LIMIT_VARIABLES = {
    "active": "OPENEXEC_MAX_ACTIVE_RUNS_PER_USER",
    "daily": "OPENEXEC_MAX_DAILY_RUNS_PER_USER",
    "total": "OPENEXEC_MAX_DAILY_RUNS_TOTAL",
    "queued": "OPENEXEC_MAX_QUEUED_RUNS",
}


@pytest.fixture
def limits(monkeypatch):
    """High limits, so that a test only meets the one that it sets itself."""

    def set_limits(**values):
        for name, value in values.items():
            monkeypatch.setenv(LIMIT_VARIABLES[name], str(value))

    set_limits(active=1000, daily=1000, total=1000, queued=1000)
    monkeypatch.setattr(orchestration, "run_deliberation", lambda *args, **kwargs: None)
    return set_limits


def _submit(client, prompt="Should we expand?", agents=("ceo",)):
    return client.post(
        "/decisions", json={"prompt": prompt, "agents": list(agents), "teamModeEnabled": False}
    )


def test_active_limit_is_per_user_and_ends_when_a_run_ends(client, other_user_client, limits):
    limits(active=1)
    run_id = _submit(client).json()["runId"]

    refused = _submit(client)
    assert refused.status_code == 429
    assert "in progress" in refused.json()["detail"]
    assert _submit(other_user_client).status_code == 202

    client.post(f"/decisions/{run_id}/stop")
    assert _submit(client).status_code == 202


def test_deleting_a_decision_does_not_return_the_daily_allowance(client, limits):
    limits(daily=1)
    run_id = _submit(client).json()["runId"]
    client.post(f"/decisions/{run_id}/stop")
    assert client.delete(f"/decisions/{run_id}").status_code == 204

    assert _submit(client).status_code == 429


def test_daily_limit_counts_only_the_last_24_hours(client, limits):
    limits(daily=1)
    assert _submit(client).status_code == 202
    with db.connection() as conn:
        conn.execute("UPDATE run_starts SET created_at = now() - interval '25 hours'")

    assert _submit(client).status_code == 202


def test_total_limit_applies_across_users(client, other_user_client, limits):
    limits(total=1)
    assert _submit(client).status_code == 202
    assert _submit(other_user_client).status_code == 429


def test_a_refused_submit_leaves_nothing_behind(client, limits):
    limits(daily=0)
    assert _submit(client).status_code == 429
    assert client.get("/decisions").json()["items"] == []
    with db.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM run_starts").fetchone()["n"] == 0


def test_a_full_queue_refuses_new_runs(client, limits):
    """A stopped run holds its worker thread until its turn, so the count comes
    from the runs this process holds and not from their status."""
    limits(queued=1)
    orchestration._register_cancel_event("held-run")
    try:
        assert _submit(client).status_code == 429
    finally:
        orchestration._unregister_cancel_event("held-run")
    assert _submit(client).status_code == 202


def test_parallel_submits_cannot_pass_the_limit(_reset_tables):
    limits = RunLimits(active_per_user=100, daily_per_user=1, daily_total=100, max_queued=100)
    start = threading.Barrier(5)
    results = []

    def submit():
        start.wait()
        try:
            results.append(repo.create_decision("q", [], False, None, "user", limits))
        except repo.RunLimitReached:
            results.append(None)

    threads = [threading.Thread(target=submit) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 5
    assert len([r for r in results if r]) == 1


@pytest.mark.parametrize("prompt", ["", "  \n ", "\x00", "a" * 10_001])
def test_a_prompt_that_is_empty_or_too_long_is_refused(client, limits, prompt):
    assert _submit(client, prompt=prompt).status_code == 422


def test_the_longest_permitted_prompt_is_kept_whole(client, limits):
    run_id = _submit(client, prompt="a" * 10_000).json()["runId"]
    assert client.get(f"/decisions/{run_id}").json()["prompt"] == "a" * 10_000


def test_agents_must_be_known_and_are_not_repeated(client, limits):
    assert _submit(client, agents=["ceo", "intern"]).status_code == 422

    run_id = _submit(client, agents=["cfo", "ceo", "cfo"]).json()["runId"]
    assert repo.get_decision(run_id)["requested_agents"] == ["cfo", "ceo"]
