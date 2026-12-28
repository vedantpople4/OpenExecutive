"""The server log outlives a deleted decision, so it must not hold its text."""

import io
import json
import logging
import logging.config
import re
import threading
import time
from pathlib import Path

import pytest
import requests
import uvicorn
from fastapi.testclient import TestClient
from openexec.agents import register_default_agents, registry
from openexec.ai.client import AIClient
from openexec.ai.ollama_provider import OllamaProvider

from app import db
from app.main import app
from app.repositories import decisions as decisions_repo
from app.services import orchestration

SECRET = "zebra-merger"
LOG_CONFIG = Path(__file__).parents[1] / "log_config.json"


@pytest.fixture
def fresh_agents(monkeypatch, tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text('{"ai": {"model": "stub"}}')
    monkeypatch.setenv("OPENEXEC_SETTINGS_PATH", str(settings))
    # The app registers these at startup, and keeps the instances. Fresh ones here
    # read the settings above and do not reach other tests.
    monkeypatch.setattr(registry, "_agents", {})
    monkeypatch.setattr(registry, "_classes", {})
    register_default_agents()


@pytest.fixture
def server_log():
    """The log as the container writes it, from the file that the Dockerfile names."""
    root = logging.getLogger()
    before = root.handlers[:], root.level
    logging.config.dictConfig(json.loads(LOG_CONFIG.read_text()))
    log = io.StringIO()
    root.handlers[0].setStream(log)
    yield log
    root.handlers[:], root.level = before
    logging.getLogger("app").setLevel(logging.NOTSET)


@pytest.mark.parametrize(
    "answer",
    [json.dumps({"summary": SECRET, "position": SECRET, "board_summary": SECRET}), f"I cannot answer about the {SECRET}."],
    ids=["valid answer", "answer that is not JSON"],
)
def test_a_run_prints_neither_the_question_nor_the_answer(
    client, monkeypatch, fresh_agents, capfd, answer
):
    calls = []

    def complete(self, prompt, **kwargs):
        calls.append(prompt)
        return answer

    monkeypatch.setattr(OllamaProvider, "complete", complete)
    monkeypatch.setattr(AIClient, "_self_correct", lambda self, *a, **k: answer)

    response = client.post(
        "/decisions",
        json={"prompt": f"Approve the {SECRET}?", "agents": [], "teamModeEnabled": True},
    )

    assert response.status_code == 202
    assert any(SECRET in prompt for prompt in calls)
    with db.connection() as conn:
        status = conn.execute("SELECT status FROM decisions").fetchone()["status"]
    assert status == "completed"
    out, err = capfd.readouterr()
    assert "BOARD SIMULATION" in out
    assert ("Failed to parse" in out) == (not answer.startswith("{"))
    assert SECRET not in out + err


def test_a_provider_error_prints_its_type_and_status_only(
    client, monkeypatch, fresh_agents, capfd
):
    def refuse(*args, **kwargs):
        response = requests.Response()
        response.status_code = 401
        response.reason = SECRET
        response.url = f"http://llm.invalid/{SECRET}"
        response.raw = io.BytesIO()
        return response

    monkeypatch.setattr(requests, "post", refuse)
    monkeypatch.setattr("time.sleep", lambda seconds: None)

    client.post(
        "/decisions", json={"prompt": f"Approve the {SECRET}?", "agents": [], "teamModeEnabled": True}
    )

    out, err = capfd.readouterr()
    assert "RuntimeError <- HTTPError 401" in out
    assert SECRET not in out + err


def test_a_failed_run_logs_its_id_and_error_type(client, monkeypatch, server_log):
    def fail(self):
        raise ValueError(f"cannot read {SECRET}")

    monkeypatch.setattr(orchestration.Orchestrator, "run", fail)

    run_id = client.post(
        "/decisions", json={"prompt": SECRET, "agents": [], "teamModeEnabled": False}
    ).json()["runId"]

    log = server_log.getvalue()
    assert re.search(rf"^\d{{4}}-\S+ \S+ INFO \S+: Run {run_id} started$", log, re.M)
    assert re.search(rf"^\d{{4}}-\S+ \S+ ERROR \S+: Run {run_id} failed: ValueError$", log, re.M)
    assert SECRET not in log


def test_an_unhandled_error_logs_a_traceback_that_the_response_id_finds(
    client, monkeypatch, server_log
):
    def fail(**kwargs):
        try:
            raise KeyError(SECRET)
        except KeyError as exc:
            raise ValueError(f"cannot list {SECRET}") from exc

    monkeypatch.setattr(decisions_repo, "list_decisions", fail)
    quiet = TestClient(app, cookies=client.cookies, raise_server_exceptions=False)

    response = quiet.get("/decisions")

    log = server_log.getvalue()
    request_id = response.headers["X-Request-ID"]
    assert response.status_code == 500
    assert request_id in response.json()["detail"]
    assert f"Unhandled error, request ID {request_id}" in log
    assert "in list_decisions" in log
    assert "builtins.ValueError\ncaused by:\n" in log
    assert "builtins.KeyError" in log
    assert SECRET not in log + response.text


def test_the_access_log_has_no_search_words(client, server_log):
    # A real server, because uvicorn itself writes this line. log_config=None keeps
    # the config that server_log applied from the same file.
    server = uvicorn.Server(uvicorn.Config(app, port=0, lifespan="off", log_config=None))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        while not server.started:
            assert thread.is_alive()
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        response = requests.get(
            f"http://127.0.0.1:{port}/decisions",
            params={"q": SECRET},
            headers={"Cookie": "; ".join(f"{c.name}={c.value}" for c in client.cookies.jar)},
            timeout=5,
        )
    finally:
        server.should_exit = True
        thread.join()

    log = server_log.getvalue()
    assert response.status_code == 200
    assert re.search(
        r'^\d{4}-\S+ \S+ INFO uvicorn\.access: 127\S+ - "GET /decisions HTTP/1\.1" 200$', log, re.M
    )
    assert SECRET not in log
