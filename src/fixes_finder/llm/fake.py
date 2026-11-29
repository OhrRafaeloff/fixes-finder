"""A scripted Chat for tests and CI: no network, no key, fully predictable."""

from fixes_finder.llm.base import LLMResponse, ToolCall, Usage


class FakeChat:
    """Replays a fixed list of responses, one per `send`, and records what it was sent."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self.responses = list(responses)
        self.sent: list[tuple[str | None, list[tuple[ToolCall, str]] | None]] = []
        self.usage = Usage()

    def send(
        self,
        user_text: str | None = None,
        tool_results: list[tuple[ToolCall, str]] | None = None,
    ) -> LLMResponse:
        self.sent.append((user_text, tool_results))
        if not self.responses:
            raise AssertionError("FakeChat ran out of scripted responses")
        response = self.responses.pop(0)
        self.usage.input_tokens += response.usage.input_tokens
        self.usage.output_tokens += response.usage.output_tokens
        return response


def reply(text: str) -> LLMResponse:
    """A final text answer."""
    return LLMResponse(text=text, tool_calls=[], usage=Usage(input_tokens=10, output_tokens=5))


def tool_call(name: str, **args: object) -> LLMResponse:
    """A turn where the model asks for one tool."""
    call = ToolCall(id=f"call-{name}", name=name, args=dict(args))
    return LLMResponse(text=None, tool_calls=[call], usage=Usage(input_tokens=10, output_tokens=5))
