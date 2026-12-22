"""web_search is a soft dependency: any failure means no results, never a crash."""

import sys
from types import SimpleNamespace

import pytest

from openexec.data.websearch import web_search


@pytest.fixture
def fake_ddgs(monkeypatch):
    def install(text):
        class DDGS:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        DDGS.text = staticmethod(text)
        monkeypatch.setitem(sys.modules, "ddgs", SimpleNamespace(DDGS=DDGS))
    return install


def test_maps_results_and_passes_the_limit(fake_ddgs):
    seen = []

    def text(query, max_results):
        seen.append((query, max_results))
        return iter([{"title": "T", "href": "http://x", "body": "B"}, {}])

    fake_ddgs(text)
    assert web_search("gpus", max_results=2) == [
        {"title": "T", "url": "http://x", "content": "B"},
        {"title": "", "url": "", "content": ""},
    ]
    assert seen == [("gpus", 2)]


def test_search_failure_returns_nothing(fake_ddgs):
    def text(query, max_results):
        raise RuntimeError("rate limited")

    fake_ddgs(text)
    assert web_search("gpus") == []


def test_missing_package_returns_nothing(monkeypatch):
    monkeypatch.setitem(sys.modules, "ddgs", None)
    assert web_search("gpus") == []
