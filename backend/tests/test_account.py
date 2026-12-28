"""Account deletion. Supabase's auth.users is not in a plain Postgres, so a small
stand-in is created for these tests and removed after them."""

import pytest
from openexec.events import AgentSpeaking
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.repositories import decisions as repo
from app.repositories import events as events_repo
from app.services import orchestration

from tests.conftest import OTHER_USER_ID, TEST_USER_ID


@pytest.fixture
def auth_users(_reset_tables):
    with db.connection() as conn:
        conn.execute("CREATE SCHEMA auth")
        conn.execute("CREATE TABLE auth.users (id uuid PRIMARY KEY)")
        conn.execute("INSERT INTO auth.users VALUES (%s), (%s)", (TEST_USER_ID, OTHER_USER_ID))
    yield
    with db.connection() as conn:
        conn.execute("DROP SCHEMA auth CASCADE")


@pytest.fixture
def no_model(monkeypatch):
    monkeypatch.setattr(orchestration, "run_deliberation", lambda *args, **kwargs: None)


def _submit(client):
    return client.post(
        "/decisions", json={"prompt": "Should we expand?", "agents": [], "teamModeEnabled": False}
    )


def _rows(query, *args):
    with db.connection() as conn:
        return conn.execute(query, args).fetchall()


def test_delete_removes_the_account_and_only_its_data(
    client, other_user_client, auth_users, no_model
):
    mine = _submit(client).json()["runId"]
    theirs = _submit(other_user_client).json()["runId"]
    for run_id in (mine, theirs):
        events_repo.append_event(run_id, sk="1", event={"event_id": "e", "type": "t"})

    response = client.delete("/account")

    assert response.status_code == 204
    assert 'oe_session=""' in response.headers["set-cookie"]
    assert [str(r["id"]) for r in _rows("SELECT id FROM auth.users")] == [OTHER_USER_ID]
    assert [r["id"] for r in _rows("SELECT id FROM decisions")] == [theirs]
    assert [r["aggregate_id"] for r in _rows("SELECT aggregate_id FROM events")] == [theirs]
    assert _rows("SELECT 1 FROM run_starts WHERE user_id = %s", TEST_USER_ID) == []


def test_another_device_cannot_start_a_run_after_deletion(client, auth_users, no_model):
    other_device = TestClient(app, headers=client.headers, cookies=client.cookies)
    client.delete("/account")

    assert _submit(other_device).status_code == 401
    assert _rows("SELECT 1 FROM decisions") == []


def test_deletion_does_not_return_the_total_allowance(
    client, other_user_client, auth_users, no_model, monkeypatch
):
    monkeypatch.setenv("OPENEXEC_MAX_DAILY_RUNS_TOTAL", "1")
    assert _submit(client).status_code == 202
    client.delete("/account")

    assert _submit(other_user_client).status_code == 429


def test_deletion_stops_a_run_in_progress(client, auth_users, monkeypatch):
    """The run is mid-call when the account goes. It must stop, free the queue,
    and leave nothing behind, whatever it still tries to write."""
    seen = {}

    def run(self):
        assert client.delete("/account").status_code == 204
        seen["cancelled"] = self.state.cancel_event.is_set()
        late = AgentSpeaking(event_id="late", aggregate_id="", agent_name="cfo")
        self.event_store.append(late)

    monkeypatch.setattr(orchestration.Orchestrator, "run", run)
    _submit(client)

    assert seen == {"cancelled": True}
    assert orchestration.held_run_ids() == []
    assert not orchestration._run_lock.locked()
    assert _rows("SELECT 1 FROM decisions") == []
    assert _rows("SELECT 1 FROM events") == []


def test_without_supabase_nothing_is_deleted_and_the_caller_is_told(client, no_model):
    run_id = _submit(client).json()["runId"]

    assert client.delete("/account").status_code == 503
    assert repo.get_decision(run_id) is not None


def test_deletion_needs_a_session_and_a_matching_origin(client, anon_client, auth_users):
    origin = {"Origin": "http://localhost:5173"}
    assert anon_client.delete("/account", headers=origin).status_code == 401
    assert client.delete("/account", headers={"Origin": "https://evil.example"}).status_code == 403
    assert len(_rows("SELECT id FROM auth.users")) == 2
