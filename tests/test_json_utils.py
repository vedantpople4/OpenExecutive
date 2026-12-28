"""JSONPipeline: turning messy LLM output into data.

The strict xfails at the bottom are known bugs, written with the behaviour we
want. Fixing json_utils.py makes them XPASS, which fails the run until the
marker is removed.
"""

import json
import sys
from unittest.mock import Mock

import pytest

from openexec.ai.client import AIClient
from openexec.ai.json_utils import JSONPipeline
from openexec.ai.ollama_provider import OllamaProvider


@pytest.fixture
def pipeline():
    return JSONPipeline()


class TestParse:
    @pytest.mark.parametrize("raw, expected", [
        ('{"a": 1}', {"a": 1}),
        ("[1, 2]", [1, 2]),
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('Sure! Here you go: {"a": 1} Hope that helps.', {"a": 1}),
        ('\ufeff{"a": 1}', {"a": 1}),
        ('{"a": "x\x00\x07y"}', {"a": "xy"}),
        ('{"a": 1, "b": [1, 2,],}', {"a": 1, "b": [1, 2]}),
        ('{"a": "line one\nline two"}', {"a": "line one\nline two"}),
        ('{"a": "x\ry"}', {"a": "x\ry"}),
        (r'{"a": "He said \"go\""}', {"a": 'He said "go"'}),
        ("{'a': 1}", {"a": 1}),
        ("{a: 1}", {"a": 1}),
    ], ids=["object", "array", "fenced", "surrounding-prose", "bom", "control-chars",
            "trailing-commas", "raw-newline", "raw-cr-in-string", "escaped-quotes",
            "single-quotes", "unquoted-key"])
    def test_recovers_data(self, pipeline, raw, expected):
        assert pipeline.parse(raw) == expected

    def test_apostrophes_in_a_comment_and_in_trailing_prose(self, pipeline):
        raw = '{"a": 1, // it\'s ok\n "b": 2} that\'s it'
        assert pipeline.parse(raw) == {"a": 1, "b": 2}

    @pytest.mark.parametrize("raw", ["", "no json here", "3 options", '{"a": 1'])
    def test_unparseable_text_raises_without_the_text(self, pipeline, raw):
        with pytest.raises(ValueError, match="Failed to parse") as exc_info:
            pipeline.parse(raw)
        assert str(exc_info.value).endswith(f"({len(raw)} characters).")


class TestSelfCorrection:
    def test_not_called_when_the_text_already_parses(self, pipeline):
        def explode(*args, **kwargs):
            raise AssertionError("correction should not run")

        assert pipeline.parse('{"a": 1}', correct_fn=explode) == {"a": 1}

    def test_uses_the_corrected_text(self, pipeline):
        calls = []

        def correct(broken, system_prompt=None):
            calls.append((broken, system_prompt))
            return '```json\n{"fixed": true}\n```'

        assert pipeline.parse("garbage", system_prompt="sys", correct_fn=correct) == {"fixed": True}
        assert calls == [("garbage", "sys")]

    def test_corrected_text_may_need_json5(self, pipeline):
        assert pipeline.parse("garbage", correct_fn=lambda *a, **k: "{'a': 1}") == {"a": 1}

    def test_feeds_each_failed_correction_into_the_next(self, pipeline):
        replies = iter(["still bad", '{"a": 1}'])
        seen = []

        def correct(broken, system_prompt=None):
            seen.append(broken)
            return next(replies)

        assert pipeline.parse("bad", max_correction_attempts=2, correct_fn=correct) == {"a": 1}
        assert seen == ["bad", "still bad"]

    def test_gives_up_after_the_attempt_limit(self, pipeline):
        calls = []

        def correct(broken, system_prompt=None):
            calls.append(broken)
            return "nope"

        with pytest.raises(ValueError, match="after 4 layers"):
            pipeline.parse("bad", max_correction_attempts=3, correct_fn=correct)
        assert len(calls) == 3


def test_without_json5_only_strict_json_parses(pipeline, monkeypatch):
    monkeypatch.setitem(sys.modules, "json5", None)
    assert pipeline.parse('{"a": 1}') == {"a": 1}
    with pytest.raises(ValueError):
        pipeline.parse("{'a': 1}")


class TestKnownBugs:
    @pytest.mark.xfail(strict=True, raises=ValueError,
                       reason="fix_unquoted_key drops the value's opening quote/bracket")
    @pytest.mark.parametrize("raw, expected", [
        ('{title: "x"}', {"title": "x"}),
        ('{a: {"b": 1}}', {"a": {"b": 1}}),
    ])
    def test_unquoted_key_before_string_or_object(self, pipeline, raw, expected):
        assert pipeline.parse(raw) == expected

    @pytest.mark.xfail(strict=True, raises=ValueError,
                       reason="fix_unquoted_key also rewrites text inside string values")
    def test_valid_json_with_colon_bracket_in_a_string(self, pipeline):
        data = {"summary": "Options: [A, B]"}
        assert pipeline.parse(json.dumps(data)) == data

    @pytest.mark.xfail(strict=True, raises=ValueError,
                       reason="_preprocess counts brackets inside strings")
    def test_valid_json_with_unbalanced_bracket_in_a_string(self, pipeline):
        data = {"summary": "bad } brace", "ok": True}
        assert pipeline.parse(json.dumps(data)) == data

    @pytest.mark.xfail(strict=True, raises=ValueError,
                       reason="_preprocess turns CR into a literal backslash-r outside strings")
    def test_valid_json_with_crlf_line_endings(self, pipeline):
        assert pipeline.parse('{\r\n"a": 1\r\n}') == {"a": 1}

    @pytest.mark.xfail(strict=True, reason="_preprocess deletes tabs, joining the words")
    def test_raw_tab_inside_a_string_keeps_words_apart(self, pipeline):
        assert pipeline.parse('{"a": "one\ttwo"}')["a"].split() == ["one", "two"]

    @pytest.mark.xfail(strict=True, reason="text clean-up also changes string values")
    @pytest.mark.parametrize("raw, expected", [
        ('{"a": "[x,]"}', {"a": "[x,]"}),
        ('{"a": "x\n```json\ny"}', {"a": "x\n```json\ny"}),
        ('{"a": "x\ufeffy"}', {"a": "x\ufeffy"}),
        ("{'a': 'x } y'} trailing", {"a": "x } y"}),
        ("{'a': 'x\ty\r\nz'}", {"a": "x\ty\r\nz"}),
    ], ids=["comma-bracket", "code-fence", "bom", "single-quoted-bracket",
            "single-quoted-raw-whitespace"])
    def test_string_values_are_not_changed(self, pipeline, raw, expected):
        assert pipeline.parse(raw) == expected

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="_self_correct deletes fence lines inside strings")
    @pytest.mark.parametrize("wrap", [AIClient, lambda provider: provider],
                             ids=["client", "provider"])
    def test_corrected_string_values_are_not_changed(self, wrap, monkeypatch):
        client = wrap(OllamaProvider({"base_url": "http://localhost", "model": "m"}))
        replies = iter(["garbage", '```json\n{"a": "x\n```json\ny"}\n```'])

        def post(*args, **kwargs):
            response = Mock()
            response.json.return_value = {"choices": [{"message": {"content": next(replies)}}]}
            return response

        monkeypatch.setattr("requests.post", post)
        assert client.complete_json("question") == {"a": "x\n```json\ny"}
