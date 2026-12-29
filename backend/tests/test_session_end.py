"""A session that Supabase ended must stop working in this API at once. The cookie
names the session, and Supabase deletes the row of a session that it ends."""

import asyncio
import time
from functools import partial

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Request
from fastapi.testclient import TestClient
from itsdangerous import URLSafeTimedSerializer
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app import auth, db
from app.main import app
from app.routers import events as events_router
from app.services import event_bus
from tests.conftest import (
    OTHER_SESSION_ID,
    TEST_SESSION_ID,
    TEST_USER_ID,
    _cookie_for,
)

ORIGIN = {"Origin": "http://localhost:5173"}
SECOND_SESSION_ID = "99999999-0000-0000-0000-000000000002"

ROUTES = [
    ("POST", "/decisions"),
    ("GET", "/decisions"),
    ("GET", "/decisions/run-1"),
    ("DELETE", "/decisions/run-1"),
    ("POST", "/decisions/run-1/stop"),
    ("GET", "/decisions/run-1/events"),
    ("GET", "/compare?old=run-1&new=run-2"),
    ("GET", "/dashboard"),
    ("DELETE", "/account"),
]


def _execute(query, *args):
    with db.connection() as conn:
        conn.execute(query, args)


def _device(session_id):
    device = TestClient(app, headers=ORIGIN)
    name, value = _cookie_for(TEST_USER_ID, session_id)
    device.cookies.set(name, value)
    return device


def _call(client, method, path):
    body = {"prompt": "x", "agents": []} if method == "POST" and path == "/decisions" else None
    return client.request(method, path, json=body)


def test_a_new_route_is_added_to_the_list_above_or_is_public_on_purpose():
    public = {"/health", "/health/db", "/agents", "/agents/{name}/prompt", "/teams", "/auth/session"}
    listed = {(method, path.split("?")[0].replace("run-1", "{run_id}")) for method, path in ROUTES}

    paths = app.openapi()["paths"]
    assert listed == {
        (method.upper(), path) for path in paths.keys() - public for method in paths[path]
    }


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_refuses_an_ended_session(client, supabase_auth, method, path):
    assert client.get("/decisions").status_code == 200
    _execute("DELETE FROM auth.sessions WHERE id = %s", TEST_SESSION_ID)

    assert _call(client, method, path).status_code == 401


def test_sign_out_everywhere_ends_only_that_users_sessions(
    client, other_user_client, supabase_auth
):
    _execute("INSERT INTO auth.sessions VALUES (%s, %s)", SECOND_SESSION_ID, TEST_USER_ID)
    other_device = _device(SECOND_SESSION_ID)
    assert other_device.get("/decisions").status_code == 200

    _execute("DELETE FROM auth.sessions WHERE user_id = %s", TEST_USER_ID)

    assert client.get("/decisions").status_code == 401
    assert other_device.get("/decisions").status_code == 401
    assert other_user_client.get("/decisions").status_code == 200


def test_a_password_change_ends_the_other_sessions_and_not_its_own(client, supabase_auth):
    _execute("INSERT INTO auth.sessions VALUES (%s, %s)", SECOND_SESSION_ID, TEST_USER_ID)
    other_device = _device(SECOND_SESSION_ID)

    # What Supabase does in the transaction that saves the password.
    _execute(
        "DELETE FROM auth.sessions WHERE id != %s AND user_id = %s", TEST_SESSION_ID, TEST_USER_ID
    )

    assert other_device.get("/decisions").status_code == 401
    assert client.get("/decisions").status_code == 200


def test_account_deletion_ends_every_session_of_the_user(
    client, other_user_client, supabase_auth
):
    _execute("INSERT INTO auth.sessions VALUES (%s, %s)", SECOND_SESSION_ID, TEST_USER_ID)
    other_device = _device(SECOND_SESSION_ID)

    assert client.delete("/account").status_code == 204

    assert other_device.get("/decisions").status_code == 401
    assert other_user_client.get("/decisions").status_code == 200


def test_a_session_past_its_last_time_is_refused(client, supabase_auth):
    _execute("UPDATE auth.sessions SET not_after = now() + interval '1 minute'")
    assert client.get("/decisions").status_code == 200
    _execute("UPDATE auth.sessions SET not_after = now() - interval '1 minute'")
    assert client.get("/decisions").status_code == 401


def test_a_cookie_that_names_no_session_is_refused(client, supabase_auth):
    assert _device(None).get("/decisions").status_code == 401


def test_a_cookie_from_before_the_session_id_is_refused(client):
    old = URLSafeTimedSerializer(auth._settings.session_secret, salt="openexec.session")
    device = TestClient(app, cookies={"oe_session": old.dumps(TEST_USER_ID)})

    assert device.get("/decisions").status_code == 401


@pytest.fixture
def token(monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    stub = type("Key", (), {"key": key.public_key()})
    monkeypatch.setattr(auth.jwk_client, "get_signing_key_from_jwt", lambda token: stub)
    claims = {
        "sub": TEST_USER_ID,
        "aud": "authenticated",
        "exp": int(time.time()) + 3600,
        "session_id": TEST_SESSION_ID,
    }
    return jwt.encode(claims, key, algorithm="ES256")


def test_a_token_gives_a_cookie_only_while_its_session_continues(supabase_auth, token):
    # https because the cookie is Secure.
    browser = TestClient(app, base_url="https://testserver")
    assert browser.post("/auth/session", json={"access_token": token}).status_code == 200
    assert browser.get("/decisions").status_code == 200

    _execute("DELETE FROM auth.sessions WHERE id = %s", TEST_SESSION_ID)

    assert browser.get("/decisions").status_code == 401
    refused = browser.post("/auth/session", json={"access_token": token})
    assert refused.status_code == 401
    assert "set-cookie" not in refused.headers


def test_sign_in_works_without_supabase_auth_tables(_reset_tables, token):
    browser = TestClient(app, base_url="https://testserver")
    assert browser.post("/auth/session", json={"access_token": token}).status_code == 200
    assert browser.get("/decisions").status_code == 200


def test_an_open_stream_stops_when_its_session_ends(client, supabase_auth, monkeypatch):
    """The stream never goes silent, so a check that waits for silence never runs."""
    monkeypatch.setattr(events_router, "_HEARTBEAT_SECONDS", 0.05)
    run_id = "run-ended-session"
    name, value = _cookie_for(TEST_USER_ID)
    request = Request({"type": "http", "headers": [(b"cookie", f"{name}={value}".encode())]})
    require_session = partial(auth.get_current_user, request)

    async def scenario():
        received = []

        async def consume():
            async for chunk in events_router.event_stream(run_id, True, require_session):
                received.append(chunk)

        consumer = asyncio.create_task(consume())

        async def publish(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end and not consumer.done():
                event_bus.publish(run_id, {"type": "agent_speaking", "event_id": "e"})
                await asyncio.sleep(0.005)

        await publish(0.2)
        assert not consumer.done()
        assert any(chunk.startswith("data: ") for chunk in received)

        _execute("DELETE FROM auth.sessions WHERE id = %s", TEST_SESSION_ID)
        await publish(2)
        assert consumer.done()

    asyncio.run(scenario())
    assert event_bus._subscribers.get(run_id) in (None, [])


@pytest.fixture
def limited_role(database_url, supabase_auth, monkeypatch):
    """A database role that can use the app's tables and nothing in auth.sessions."""
    role = sql.Identifier("openexec_limited_test")
    _execute(sql.SQL("DROP ROLE IF EXISTS {}").format(role))
    _execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD 'x'").format(role))
    _execute(sql.SQL("GRANT USAGE ON SCHEMA auth TO {}").format(role))
    _execute(sql.SQL("GRANT SELECT ON decisions TO {}").format(role))
    as_owner = partial(_as_owner, database_url)
    monkeypatch.setenv(
        "DATABASE_URL", make_conninfo(database_url, user="openexec_limited_test", password="x")
    )
    yield as_owner
    monkeypatch.setenv("DATABASE_URL", database_url)
    _execute(sql.SQL("DROP OWNED BY {}").format(role))
    _execute(sql.SQL("DROP ROLE {}").format(role))


def _as_owner(database_url, query):
    with psycopg.connect(database_url) as conn:
        conn.execute(query)


def _assert_refused_with_a_cause(client, caplog, cause):
    response = client.get("/decisions")

    assert response.status_code == 503
    assert f"Session check failed: {cause}." in caplog.text
    for private in (TEST_USER_ID, TEST_SESSION_ID, OTHER_SESSION_ID):
        assert private not in caplog.text + response.text


def test_no_permission_refuses_the_request_and_logs_the_cause(client, limited_role, caplog):
    _assert_refused_with_a_cause(client, caplog, "InsufficientPrivilege")


def test_row_level_security_refuses_the_request_and_logs_the_cause(client, limited_role, caplog):
    """Postgres reports no error here. It only shows no rows, for a session that is live."""
    limited_role("GRANT SELECT ON auth.sessions TO openexec_limited_test")
    assert client.get("/decisions").status_code == 200

    limited_role("ALTER TABLE auth.sessions ENABLE ROW LEVEL SECURITY")

    _assert_refused_with_a_cause(client, caplog, "SessionsHidden")


def test_a_database_that_does_not_answer_refuses_the_request(client, monkeypatch):
    with monkeypatch.context() as broken:
        broken.setenv("DATABASE_URL", "postgresql://localhost:1/none")
        db.get_pool().timeout = 0.1
        assert client.get("/decisions").status_code == 503
    assert client.get("/decisions").status_code == 200
