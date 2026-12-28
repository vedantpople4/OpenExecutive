"""Two processes that write to one store at the same time must not lose data."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from openexec.compare import list_decisions, load_decision

WRITES = 20

# Each process opens the store first, as each `openexec` command does.
WRITER = """
import sys
from pathlib import Path
from openexec.decision_tracker import decision_tracker
from openexec.feedback import feedback_system
from openexec.knowledge_base import knowledge_base
from openexec.memory import memory_system

store, name, writes = sys.argv[1], sys.argv[2], int(sys.argv[3])
print("ready", flush=True)
sys.stdin.readline()
for i in range(writes):
    key = f"{name}-{i}"
    if store == "decisions":
        decision_tracker.log_decision(key, {"executive_summary": key}, [])
    elif store == "memory":
        memory_system.store_conversation(key, {})
    elif store == "feedback":
        feedback_system.record_feedback(key, "cfo", "r", 4, "ok")
    else:
        Path(key).write_text(key)
        knowledge_base.ingest_document(key)
"""


@pytest.fixture
def write_from_two_processes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def write(store):
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent)}
        writers = [
            subprocess.Popen([sys.executable, "-c", WRITER, store, name, str(WRITES)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
            for name in ("a", "b")
        ]
        for writer in writers:
            assert writer.stdout.readline() == "ready\n"
        for writer in writers:
            writer.stdin.write("go\n")
            writer.stdin.flush()
        for writer in writers:
            writer.communicate(timeout=60)
            assert writer.returncode == 0
        return {f"{name}-{i}" for name in ("a", "b") for i in range(WRITES)}

    return write


def test_each_decision_keeps_its_file_and_its_references(write_from_two_processes):
    expected = write_from_two_processes("decisions")
    decisions = list_decisions(limit=None)
    assert {d["record"]["prompt"] for d in decisions} == expected
    for index, decision in enumerate(decisions, 1):
        for reference in (index, decision["timestamp"], decision["file_path"]):
            assert load_decision(reference) == decision["record"]


def test_memory_keeps_each_conversation(write_from_two_processes):
    expected = write_from_two_processes("memory")
    index = json.loads(Path("memory/memory_index.json").read_text())
    assert {c["prompt"] for c in index["conversations"]} == expected


def test_feedback_keeps_each_rating(write_from_two_processes):
    expected = write_from_two_processes("feedback")
    log = json.loads(Path("feedback/feedback_log.json").read_text())
    assert {entry["decision_id"] for entry in log} == expected
    scores = json.loads(Path("feedback/agent_scores.json").read_text())
    assert scores["CFO"]["total_ratings"] == len(expected)


def test_knowledge_base_keeps_each_document(write_from_two_processes):
    expected = write_from_two_processes("kb")
    index = json.loads(Path("knowledge_base/kb_index.json").read_text())
    assert {d["filename"] for d in index["documents"]} == expected
