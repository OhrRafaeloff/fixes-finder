"""Gemini adapter: turns our small `Chat` interface into google-genai calls."""

import json
from typing import Any

from google import genai
from google.genai import errors, types

from fixes_finder.llm.base import LLMResponse, ToolCall, ToolSpec, Usage
from fixes_finder.llm.cache import DiskCache
from fixes_finder.llm.retry import with_retry
from fixes_finder.llm.throttle import RateLimiter

RETRY_CODES = {429, 500, 502, 503, 504}  # rate limited or server trouble


def is_retryable(exc: Exception) -> bool:
    return isinstance(exc, errors.APIError) and exc.code in RETRY_CODES


class GeminiChat:
    def __init__(
        self,
        client: Any,  # genai.Client, or a stub in tests
        model: str,
        system: str,
        tools: list[ToolSpec],
        limiter: RateLimiter | None = None,
        cache: DiskCache | None = None,
    ) -> None:
        self.client, self.model = client, model
        self.limiter, self.cache = limiter, cache
        self.history: list[types.Content] = []
        self.usage = Usage()  # running total for this conversation
        self.config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=t.name,
                            description=t.description,
                            parameters_json_schema=t.parameters,
                        )
                        for t in tools
                    ]
                )
            ],
            # We run the tools ourselves (pinned, sandboxed), never the SDK.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

    def send(
        self,
        user_text: str | None = None,
        tool_results: list[tuple[ToolCall, str]] | None = None,
    ) -> LLMResponse:
        parts: list[types.Part] = []
        for call, output in tool_results or []:
            fr = types.FunctionResponse(id=call.id, name=call.name, response={"output": output})
            parts.append(types.Part(function_response=fr))
        if user_text:
            parts.append(types.Part(text=user_text))
        self.history.append(types.Content(role="user", parts=parts))

        response = self._generate()
        content = response.candidates[0].content if response.candidates else None
        if content is None:
            content = types.Content(role="model", parts=[])
        # Append the model's turn exactly as returned: Gemini 3 needs its hidden
        # "thought signatures" sent back on the next request.
        self.history.append(content)

        calls = [
            ToolCall(id=fc.id or f"call-{i}", name=fc.name or "", args=dict(fc.args or {}))
            for i, fc in enumerate(response.function_calls or [])
        ]
        text = "".join(p.text for p in content.parts or [] if p.text and not p.thought) or None
        meta = response.usage_metadata
        usage = Usage(
            input_tokens=(meta.prompt_token_count or 0) if meta else 0,
            output_tokens=((meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0))
            if meta
            else 0,
        )
        self.usage.input_tokens += usage.input_tokens
        self.usage.output_tokens += usage.output_tokens
        return LLMResponse(text=text, tool_calls=calls, usage=usage)

    def _generate(self) -> types.GenerateContentResponse:
        key = DiskCache.key(
            self.model,
            self.config.model_dump_json(exclude_none=True),
            json.dumps([c.model_dump(mode="json", exclude_none=True) for c in self.history]),
        )
        if self.cache and (hit := self.cache.get(key)):
            return types.GenerateContentResponse.model_validate_json(hit)

        if self.limiter:
            estimate = sum(len(c.model_dump_json()) for c in self.history) // 4  # ~4 chars/token
            self.limiter.acquire(estimate)
        response: types.GenerateContentResponse = with_retry(
            lambda: self.client.models.generate_content(
                model=self.model, contents=self.history, config=self.config
            ),
            is_retryable,
        )
        meta = response.usage_metadata
        if self.limiter and meta and meta.prompt_token_count:
            self.limiter.correct_last(meta.prompt_token_count)
        if self.cache:
            self.cache.put(key, response.model_dump_json(exclude_none=True))
        return response


def make_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)
