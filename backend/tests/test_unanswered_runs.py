"""A run that the model never answered is a failed run, not a completed decision.
These tests run the real engine and replace only the model."""

import io
import json

import pytest
import requests
from openexec.ai.ollama_provider import OllamaProvider
from psycopg.types.json import Json

from app.db import connection
from tests.conftest import TEST_USER_ID


def _run(client, agents, teams=True):
    run_id = client.post(
        "/decisions", json={"prompt": "Should we expand?", "agents": agents, "teamModeEnabled": teams}
    ).json()["runId"]
    stream = client.get(f"/decisions/{run_id}/events").text
    events = [json.loads(line[len("data: "):]) for line in stream.splitlines() if line]
    return client.get(f"/decisions/{run_id}").json(), events


def test_a_run_with_only_placeholders_fails(client, monkeypatch, fresh_agents):
    def refuse(self, prompt, **kwargs):
        raise RuntimeError("provider text")

    monkeypatch.setattr(OllamaProvider, "complete", refuse)

    detail, events = _run(client, ["ceo", "cfo"])

    assert detail["status"] == "error"
    message = detail["error_message"]
    assert message
    assert "provider text" not in message
    assert "expand" not in message
    # A client stops at the first of these two events, so there must be only one.
    ends = [e for e in events if e["type"] in {"synthesis_completed", "error_occurred"}]
    assert [(e["type"], e.get("error_message")) for e in ends] == [("error_occurred", message)]
    [item] = client.get("/decisions").json()["items"]
    assert item["status"] == "error"
    assert client.get("/dashboard").json()["agent_alignment"] == {}


NO_ANSWER = "The AI model did not give a usable answer, so the board made no decision. "
TRY_AGAIN = NO_ANSWER + "Try again in a few minutes."
ASK_THE_OPERATOR = NO_ANSWER + (
    "A new try will not help until the site operator corrects the problem. "
    "Your question stays in your list of decisions."
)
CUT_REPLY = b'data: {"choices": [{"delta": {"content": "{"}, "finish_reason": "length"}]}\n\ndata: [DONE]\n\n'


@pytest.mark.parametrize("status, body, message, cause", [
    (401, b"provider text", ASK_THE_OPERATOR, "HTTP status 401."),
    (500, b"provider text", TRY_AGAIN, "HTTP status 500."),
    (200, CUT_REPLY, ASK_THE_OPERATOR, 'Increase "max_tokens" in the settings file.'),
], ids=["key refused", "server error", "output limit"])
def test_the_user_gets_advice_and_the_log_gets_the_cause(
    client, monkeypatch, fresh_agents, caplog, status, body, message, cause
):
    def reply(*args, **kwargs):
        response = requests.Response()
        response.status_code = status
        response.raw = io.BytesIO(body)
        return response

    monkeypatch.setattr(requests, "post", reply)
    monkeypatch.setattr("time.sleep", lambda seconds: None)

    detail, events = _run(client, ["ceo", "cfo"])

    assert detail["error_message"] == events[-1]["error_message"] == message
    [line] = [r.getMessage() for r in caplog.records if " failed: " in r.getMessage()]
    assert line.startswith(f"Run {detail['runId']} failed: ModelDidNotAnswer: ")
    assert line.endswith(cause) and line.count(cause) == 1
    assert "provider text" not in line


def test_a_run_with_one_real_analysis_report_completes(client, monkeypatch, fresh_agents):
    """The model fails for the CEO, then answers one executive, then fails again."""
    calls = []

    def answer_the_second_call(self, prompt, **kwargs):
        calls.append(prompt)
        if len(calls) != 2:
            raise RuntimeError("provider text")
        return json.dumps({"title": "Go"})

    monkeypatch.setattr(OllamaProvider, "complete", answer_the_second_call)

    detail, events = _run(client, ["ceo", "cfo"])

    assert detail["status"] == "completed"
    reports = detail["agent_reports"]
    assert (reports["ceo"]["is_fallback"], reports["cfo"]["is_fallback"]) == (True, False)
    assert reports["cfo"]["title"] == "Go"
    assert events[-1]["type"] == "synthesis_completed"


def test_a_stopped_run_stays_stopped_when_the_model_does_not_answer(client, monkeypatch, fresh_agents):
    def stop_then_refuse(self, prompt, **kwargs):
        [run] = client.get("/decisions").json()["items"]
        client.post(f"/decisions/{run['runId']}/stop")
        raise RuntimeError("provider text")

    monkeypatch.setattr(OllamaProvider, "complete", stop_then_refuse)

    detail, events = _run(client, ["ceo", "cfo"])

    assert detail["status"] == "stopped"
    assert not detail.get("error_message")
    assert "error_occurred" not in [e["type"] for e in events]


def test_a_placeholder_score_is_not_shown_as_a_score(client, monkeypatch, fresh_agents):
    """The model never answers the CEO in the first run. The CFO gives 0.9."""
    silent = ["You are the Chief Executive Officer"]

    def answer(self, prompt, system_prompt="", **kwargs):
        if any(role in system_prompt for role in silent):
            raise RuntimeError("provider text")
        return json.dumps({"title": "Go", "alignment_score": 0.9})

    monkeypatch.setattr(OllamaProvider, "complete", answer)

    mixed, _ = _run(client, ["ceo", "cfo"], teams=False)
    assert mixed["agent_reports"]["ceo"]["is_fallback"] is True
    [item] = client.get("/decisions").json()["items"]
    assert item["agentAlignment"] == {"cfo": 0.9}
    assert client.get("/dashboard").json()["agent_alignment"] == {"cfo": {"mean": 0.9, "samples": 1}}

    silent.clear()
    complete, _ = _run(client, ["ceo", "cfo"], teams=False)
    pair = {"old": mixed["runId"], "new": complete["runId"]}
    assert client.get("/compare", params=pair).json()["agent_scores"] == [
        {"agent": "ceo", "old": None, "new": 0.9, "delta": None, "old_no_answer": True, "new_no_answer": False},
        {"agent": "cfo", "old": 0.9, "new": 0.9, "delta": 0.0, "old_no_answer": False, "new_no_answer": False},
    ]


def test_decisions_that_are_already_saved(client):
    """The placeholder score of an old row is in two places. A very old row has no is_fallback key."""
    rows = {
        "run-1": {
            "agent_reports": {
                "ceo": {"alignment_score": 0.75, "is_fallback": True},
                "cfo": {"alignment_score": 0.9, "is_fallback": False},
            },
            "agent_alignment": {"ceo": 0.75, "cfo": 0.9},
        },
        "run-2": {"agent_reports": {"cfo": {"alignment_score": 0.5}, "cto": {}}, "agent_alignment": {"cfo": 0.5}},
    }
    with connection() as conn:
        for run_id, data in rows.items():
            conn.execute(
                "INSERT INTO decisions (id, user_id, status, prompt, data) VALUES (%s, %s, 'completed', 'P', %s)",
                (run_id, TEST_USER_ID, Json(data)),
            )

    items = client.get("/decisions").json()["items"]
    assert {i["runId"]: i["agentAlignment"] for i in items} == {"run-1": {"cfo": 0.9}, "run-2": {"cfo": 0.5}}
    assert client.get("/dashboard").json()["agent_alignment"] == {"cfo": {"mean": 0.7, "samples": 2}}


@pytest.mark.parametrize("reply", ['{"title": "Go"}', '{"title": "Go", "alignment_score": NaN}'])
def test_an_answer_without_a_score_is_saved_without_a_score(client, monkeypatch, fresh_agents, reply):
    monkeypatch.setattr(OllamaProvider, "complete", lambda self, prompt, **kwargs: reply)

    detail, events = _run(client, ["ceo", "cfo"], teams=False)

    assert detail["status"] == "completed"
    assert detail["agent_reports"]["cfo"]["alignment_score"] is None
    assert {e["report_data"]["alignment_score"] for e in events if e["type"] == "agent_report_generated"} == {None}
    [item] = client.get("/decisions").json()["items"]
    assert item["agentAlignment"] == {}
    assert client.get("/dashboard").json()["agent_alignment"] == {}
    pair = {"old": detail["runId"], "new": detail["runId"]}
    scores = client.get("/compare", params=pair).json()["agent_scores"]
    assert [(s["old"], s["new"], s["delta"], s["old_no_answer"]) for s in scores] == [(None, None, None, False)] * 2
