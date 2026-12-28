import socket
import time

from fastapi.testclient import TestClient

from app.main import app
from app.routers import health

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    # Present even without a lifespan run (this client never enters one), so
    # the shape is stable for callers.
    assert "settings_path" in body
    assert "settings_found" in body


def test_database_health_follows_the_database(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert client.get("/health/db").json() == {"status": "ok"}
    assert client.head("/health/db").status_code == 200

    # Accepts the connection and never answers, as a database behind a dead network does.
    with socket.create_server(("127.0.0.1", 0)) as silent:
        port = silent.getsockname()[1]
        monkeypatch.setenv("DATABASE_URL", f"postgresql://someone:hidden@127.0.0.1:{port}/x")
        monkeypatch.setattr(health, "DATABASE_CHECK_SECONDS", 0.2)
        started = time.monotonic()
        response = client.get("/health/db")

    assert response.status_code == 503
    assert response.json() == {"detail": "The database is not available."}
    assert time.monotonic() - started < 2
