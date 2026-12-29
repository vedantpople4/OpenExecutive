"""AIClient and OllamaProvider request building, JSON retry and self-correction.

requests.post is always patched, so nothing here needs a model.
"""

from unittest.mock import Mock

import pytest
import requests

from openexec.ai.client import AIClient
from openexec.ai.errors import OutputLimitReached
from openexec.ai.ollama_provider import OllamaProvider

CONFIG = {"base_url": "http://llm.test/v1/", "model": "m1", "max_retries": 0}
URL = "http://llm.test/v1/chat/completions"


def reply(content, finish_reason="stop"):
    response = Mock()
    response.json.return_value = {
        "choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}
    return response


@pytest.fixture
def post(monkeypatch):
    mock = Mock(return_value=reply("ok"))
    monkeypatch.setattr(requests, "post", mock)
    return mock


def payload(post, call=-1):
    return post.call_args_list[call].kwargs["json"]


class TestCompleteRequest:
    def test_sends_system_prompt_before_the_user_prompt(self, post):
        OllamaProvider(CONFIG).complete("question", system_prompt="be brief")
        assert post.call_args.args[0] == URL
        assert payload(post)["messages"] == [
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": "question"},
        ]

    @pytest.mark.parametrize("config, argument, expected", [
        ({}, None, 0.7),
        ({"temperature": 0.2}, None, 0.2),
        ({"temperature": 0.2}, 0.9, 0.9),
        ({"temperature_override": 0.0}, 0.9, 0.0),
    ], ids=["default", "config", "argument", "override-of-zero-wins"])
    def test_temperature_precedence(self, post, config, argument, expected):
        OllamaProvider({**CONFIG, **config}).complete("q", temperature=argument)
        assert payload(post)["temperature"] == expected

    def test_seed_and_auth_are_sent_only_when_configured(self, post):
        OllamaProvider(CONFIG).complete("q")
        assert "seed" not in payload(post)
        assert "Authorization" not in post.call_args.kwargs["headers"]

        OllamaProvider({**CONFIG, "seed": "7", "api_key": "k"}).complete("q")
        assert payload(post)["seed"] == 7
        assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer k"


@pytest.fixture(params=["provider", "client"])
def llm(request):
    """Both classes implement the same JSON contract, so test both."""
    provider = OllamaProvider({**CONFIG, "api_key": "k"})
    return provider if request.param == "provider" else AIClient(provider=provider)


@pytest.mark.parametrize("method", ["complete_json", "complete_json_with_retry"])
@pytest.mark.parametrize("system_prompt", [None, "you are the cfo"])
class TestJsonCompletion:
    def test_parses_the_first_reply(self, llm, post, method, system_prompt):
        post.return_value = reply('{"a": 1}')
        assert getattr(llm, method)("q", system_prompt=system_prompt) == {"a": 1}
        assert post.call_count == 1
        if system_prompt:
            assert payload(post)["messages"][0]["content"].startswith(system_prompt)

    def test_asks_the_model_to_correct_broken_json(self, llm, post, method, system_prompt):
        post.side_effect = [reply("not json"), reply('```json\n{"a": 1}\n```')]
        assert getattr(llm, method)("q", system_prompt=system_prompt) == {"a": 1}

        correction = payload(post)
        assert correction["temperature"] == 0.0
        assert "not json" in correction["messages"][1]["content"]
        assert post.call_args.args[0] == URL
        assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer k"

    def test_raises_when_correction_also_fails(self, llm, post, method, system_prompt):
        post.side_effect = [reply("not json"), requests.ConnectionError("down")]
        with pytest.raises(ValueError, match="after 4 layers .original: 8 characters") as error:
            getattr(llm, method)("q", system_prompt=system_prompt)
        assert "not json" not in str(error.value)


def test_max_attempts_counts_the_first_call(llm, post):
    post.return_value = reply("not json")
    with pytest.raises(ValueError):
        llm.complete_json_with_retry("q", max_attempts=3)
    assert post.call_count == 3


def test_correction_request_holds_the_full_reply(llm, post):
    broken = '{"a": "' + "x" * 5000 + '" "end": 1}'
    post.side_effect = [reply(broken), reply('{"end": 1}')]
    assert llm.complete_json("q") == {"end": 1}
    assert broken in payload(post)["messages"][1]["content"]
    assert payload(post)["max_tokens"] == payload(post, 0)["max_tokens"]


def test_a_cut_correction_is_an_error(llm, post):
    post.side_effect = [reply("not json"), reply('{"a": {"b": 1}, "c": "x')]
    with pytest.raises(ValueError, match="after 4 layers"):
        llm.complete_json("q")


@pytest.mark.parametrize("method", ["complete", "complete_json", "complete_json_with_retry"])
@pytest.mark.parametrize("cut", ['{"title": "Go", "summary": "Buy', "See [1]: we recom", "", None])
def test_a_cut_reply_is_an_error_and_the_model_cannot_complete_it(llm, post, method, cut):
    post.side_effect = [reply(cut, "length"), reply('{"title": "Go", "summary": "Buy"}')]
    with pytest.raises(OutputLimitReached, match="max_tokens"):
        getattr(llm, method)("q")
    assert post.call_count == 1


def test_a_reply_that_is_cut_after_its_json_is_complete(llm, post):
    post.return_value = reply('```json\n{"a": 1}\n```\nThis answer is', "length")
    assert llm.complete_json("q") == {"a": 1}


def test_provider_correction_keeps_the_seed(post):
    post.side_effect = [reply("not json"), reply("{}")]
    OllamaProvider({**CONFIG, "seed": 7}).complete_json("q")
    assert payload(post)["seed"] == 7


def test_client_complete_passes_arguments_through():
    provider = Mock()
    provider.complete.return_value = "answer"
    assert AIClient(provider=provider).complete("q", "sys", 10, 0.1) == "answer"
    provider.complete.assert_called_once_with(
        prompt="q", system_prompt="sys", max_tokens=10, temperature=0.1)
