import json
from types import SimpleNamespace

import openai
import pytest

from llm import LLMConfig, OpenAIBackend, StructuredOutputError
from models import Round1Output

CFG = LLMConfig(api_key="test", base_url="http://localhost", model="m")
VALID = {"agent": "Security", "findings": []}


def _usage():
    return SimpleNamespace(prompt_tokens=10, completion_tokens=5)


def _create_resp(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=_usage())


class FakeCompletions:
    def __init__(self, parse_behaviour, create_contents):
        self.parse_behaviour = parse_behaviour
        self.create_contents = list(create_contents)
        self.parse_calls = 0
        self.create_calls = 0

    async def parse(self, **kwargs):
        self.parse_calls += 1
        if isinstance(self.parse_behaviour, Exception):
            raise self.parse_behaviour
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(parsed=self.parse_behaviour))], usage=_usage()
        )

    async def create(self, **kwargs):
        self.create_calls += 1
        assert kwargs["response_format"] == {"type": "json_object"}
        return _create_resp(self.create_contents.pop(0))


def backend(parse_behaviour, create_contents=()):
    comp = FakeCompletions(parse_behaviour, create_contents)
    client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
    return OpenAIBackend(CFG, client=client), comp


def _api_error(cls, message):
    # Bypass __init__ so tests don't depend on the SDK's HTTP transport types.
    err = cls.__new__(cls)
    Exception.__init__(err, message)
    return err


def _bad_request():
    return _api_error(openai.BadRequestError, "json_schema unsupported")


async def call(b):
    return await b.complete(phase="Round 1", agent="Security", system="s", user="u", schema=Round1Output, context={})


async def test_strict_path():
    b, comp = backend(Round1Output(**VALID))
    out = await call(b)
    assert out.mode == "strict" and comp.create_calls == 0 and out.prompt_tokens == 10


async def test_bad_request_falls_back_and_disables_strict():
    b, comp = backend(_bad_request(), [json.dumps(VALID), json.dumps(VALID)])
    assert (await call(b)).mode == "json_fallback"
    await call(b)
    assert comp.parse_calls == 1 and comp.create_calls == 2


async def test_invalid_json_gets_one_repair_retry():
    b, comp = backend(ValueError("x"), ['{"agent": "Nope"}', json.dumps(VALID)])
    out = await call(b)
    assert out.mode == "json_repair" and out.prompt_tokens == 20


async def test_gives_up_after_repair():
    b, _ = backend(ValueError("x"), ["not json", "still not json"])
    with pytest.raises(StructuredOutputError):
        await call(b)


async def test_auth_errors_are_not_masked_by_fallback():
    err = _api_error(openai.AuthenticationError, "bad key")
    b, comp = backend(err)
    with pytest.raises(openai.AuthenticationError):
        await call(b)
    assert comp.create_calls == 0
