"""The interface every provider adapter (Gemini, DeepSeek, Claude, fake) implements.

The agent only talks to `Chat`, so swapping providers never touches agent code.
"""

from typing import Any, Protocol

from pydantic import BaseModel


class ToolSpec(BaseModel):
    """A tool the model may call: name, what it does, and its arguments as JSON Schema."""

    name: str
    description: str
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    """The model asking us to run one tool."""

    id: str  # lets us match each result to its call
    name: str
    args: dict[str, Any]


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class LLMResponse(BaseModel):
    """One model turn: either tool calls (keep going) or plain text (the final answer)."""

    text: str | None
    tool_calls: list[ToolCall]
    usage: Usage


class Chat(Protocol):
    """One conversation. It remembers the history itself, so callers just send the next turn."""

    usage: Usage  # running token total for the whole conversation (for cost reports)

    def send(
        self,
        user_text: str | None = None,
        tool_results: list[tuple[ToolCall, str]] | None = None,
    ) -> LLMResponse:
        """Send a user message and/or the outputs of the tools the model asked for."""
        ...
