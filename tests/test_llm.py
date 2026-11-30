"""LLM plumbing, with no network: throttle, retry, cache, Gemini adapter, answer parsing."""

from pathlib import Path
from typing import Any

import pytest
from google.genai import errors, types

from fixes_finder.agent.prompt import blame_evidence, first_message, parse_answer
from fixes_finder.llm.base import ToolCall, ToolSpec
from fixes_finder.llm.cache import DiskCache
from fixes_finder.llm.gemini import GeminiChat
from fixes_finder.llm.retry import RetriesExhaustedError, with_retry
from fixes_finder.llm.throttle import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds  # "waiting" is instant in tests


def test_throttle_waits_when_tpm_is_full() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=15, tpm=100, clock=clock, sleep=clock.sleep)
    limiter.acquire(60)
    limiter.acquire(30)
    assert clock.now == 0  # 90 tokens: fits
    limiter.acquire(30)  # 120 > 100: must wait for the first to expire
    assert clock.now >= 60


def test_throttle_waits_when_rpm_is_full() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=2, tpm=10_000, clock=clock, sleep=clock.sleep)
    for _ in range(3):
        limiter.acquire(1)
    assert clock.now >= 60


def test_retry_then_succeed_and_give_up() -> None:
    tries: list[int] = []

    def flaky() -> str:
        tries.append(1)
        if len(tries) < 3:
            raise TimeoutError
        return "ok"

    assert with_retry(flaky, lambda e: True, sleep=lambda s: None) == "ok"
    with pytest.raises(RetriesExhaustedError):
        with_retry(lambda: 1 / 0, lambda e: True, attempts=2, sleep=lambda s: None)
    with pytest.raises(ZeroDivisionError):  # not retryable: raised at once
        with_retry(lambda: 1 / 0, lambda e: False, sleep=lambda s: None)


def test_cache_roundtrip(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    key = DiskCache.key("model", "prompt")
    assert cache.get(key) is None
    cache.put(key, "{}")
    assert cache.get(key) == "{}"
    assert DiskCache.key("ab", "c") != DiskCache.key("a", "bc")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"candidates": ["abc1234"], "reason": "x"}', ["abc1234"]),
        ('Here:\n```json\n{"candidates": ["a1b2c3d", "1111111"]}\n```', ["a1b2c3d", "1111111"]),
        ('{"candidates": ["1", "2", "3", "4"]}', ["1", "2", "3"]),  # max 3
    ],
)
def test_parse_answer(text: str, expected: list[str]) -> None:
    answer = parse_answer(text)
    assert answer is not None and answer.candidates == expected


def test_blame_evidence_in_first_message() -> None:
    evidence = blame_evidence([("a" * 40, 3, "net/mlx5: add x")])
    msg = first_message("msg", "diff", evidence)
    assert "## Blame evidence" in msg and "aaaaaaaaaaaa wrote 3" in msg
    assert "only adds" in blame_evidence([])  # no old lines to blame
    assert "Blame evidence" not in first_message("msg", "diff")  # off by default


@pytest.mark.parametrize("text", [None, "", "I think it's abc1234", '{"reason": "no list"}'])
def test_parse_answer_rejects_junk(text: str | None) -> None:
    assert parse_answer(text) is None


# --- Gemini adapter against a stub client --------------------------------------


class StubModels:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = responses
        self.requests: list[list[types.Content]] = []

    def generate_content(self, model: str, contents: list[types.Content], config: Any) -> Any:
        self.requests.append(list(contents))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class StubClient:
    def __init__(self, responses: list[Any]) -> None:
        self.models = StubModels(responses)


def gemini_response(parts: list[types.Part]) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100, candidates_token_count=7
        ),
    )


SPEC = ToolSpec(name="git_log", description="d", parameters={"type": "object", "properties": {}})


def test_gemini_tool_call_then_answer(tmp_path: Path) -> None:
    call_part = types.Part(
        function_call=types.FunctionCall(id="c1", name="git_log", args={"max_count": 5}),
        thought_signature=b"sig",
    )
    error_503 = errors.ServerError(503, {"error": {"message": "overloaded"}})
    client = StubClient(
        [
            error_503,  # retried
            gemini_response([call_part]),
            gemini_response([types.Part(text='{"candidates": ["abc1234"]}')]),
        ]
    )
    chat = GeminiChat(client, "m", "sys", [SPEC], cache=DiskCache(tmp_path))

    first = chat.send(user_text="task")
    assert first.tool_calls == [ToolCall(id="c1", name="git_log", args={"max_count": 5})]

    second = chat.send(tool_results=[(first.tool_calls[0], "log output")])
    assert second.text == '{"candidates": ["abc1234"]}' and not second.tool_calls
    assert chat.usage.input_tokens == 200

    sent = client.models.requests[-1]
    assert sent[1].parts[0].thought_signature == b"sig"  # signature sent back unchanged
    assert sent[2].parts[0].function_response.response == {"output": "log output"}


@pytest.fixture(autouse=True)
def no_real_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retries in these tests must not really wait 2+ seconds."""
    monkeypatch.setattr("fixes_finder.llm.retry.time.sleep", lambda s: None)
