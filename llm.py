"""LLM backends.

`OpenAIBackend` talks to any OpenAI-compatible endpoint (GitHub Models by default).
It first tries strict structured outputs via `chat.completions.parse`, then falls back
to `json_object` mode with Pydantic validation and a single repair retry.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional, Protocol, Type, TypeVar

import openai
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

DEFAULT_BASE_URL = "https://models.github.ai/inference"
DEFAULT_MODEL = "openai/gpt-4.1"
DEFAULT_TEMPERATURE = 0.2

# Errors where switching response_format will not help.
_NON_RECOVERABLE = (
    openai.AuthenticationError,
    openai.PermissionDeniedError,
    openai.RateLimitError,
    openai.APIConnectionError,
    openai.APITimeoutError,
    openai.NotFoundError,
)


@dataclass
class LLMConfig:
    api_key: Optional[str]
    base_url: str
    model: str
    temperature: float = DEFAULT_TEMPERATURE

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)


def resolve_llm_config() -> LLMConfig:
    """OPENAI_API_KEY wins; GITHUB_TOKEN is the fallback for GitHub Models."""
    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("GITHUB_TOKEN") or None
    return LLMConfig(
        api_key=api_key,
        base_url=os.getenv("OPENAI_BASE_URL") or DEFAULT_BASE_URL,
        model=os.getenv("OPENAI_MODEL") or DEFAULT_MODEL,
        temperature=float(os.getenv("OPENAI_TEMPERATURE") or DEFAULT_TEMPERATURE),
    )


@dataclass
class CallOutcome:
    parsed: BaseModel
    mode: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMBackend(Protocol):
    kind: str  # "live" | "demo"
    model: str

    async def complete(
        self,
        *,
        phase: str,
        agent: str,
        system: str,
        user: str,
        schema: Type[T],
        context: Dict[str, Any],
    ) -> CallOutcome: ...


class StructuredOutputError(RuntimeError):
    pass


def _usage(resp: Any) -> tuple[int, int]:
    usage = getattr(resp, "usage", None)
    if not usage:
        return 0, 0
    return int(getattr(usage, "prompt_tokens", 0) or 0), int(getattr(usage, "completion_tokens", 0) or 0)


class OpenAIBackend:
    kind = "live"

    def __init__(self, config: Optional[LLMConfig] = None, client: Any = None):
        self.config = config or resolve_llm_config()
        self.model = self.config.model
        self.client = client or openai.AsyncOpenAI(
            api_key=self.config.api_key,
            base_url=self.config.base_url,
            timeout=120,
            max_retries=3,
        )
        self._strict_supported = True

    async def complete(self, *, phase, agent, system, user, schema, context) -> CallOutcome:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        prompt_tokens = completion_tokens = 0

        if self._strict_supported:
            try:
                resp = await self.client.chat.completions.parse(
                    model=self.model,
                    messages=messages,
                    response_format=schema,
                    temperature=self.config.temperature,
                )
                p, c = _usage(resp)
                prompt_tokens += p
                completion_tokens += c
                parsed = resp.choices[0].message.parsed
                if parsed is not None:
                    return CallOutcome(parsed, "strict", prompt_tokens, completion_tokens)
            except _NON_RECOVERABLE:
                raise
            except openai.BadRequestError:
                # Endpoint/model rejects json_schema response_format; stop trying it.
                self._strict_supported = False
            except Exception:
                pass

        return await self._json_fallback(messages, schema, prompt_tokens, completion_tokens)

    async def _json_fallback(self, messages, schema, prompt_tokens, completion_tokens) -> CallOutcome:
        schema_hint = json.dumps(schema.model_json_schema())
        messages = [
            {
                "role": "system",
                "content": messages[0]["content"]
                + f"\n\nRespond with a single JSON object only, conforming to this JSON Schema:\n{schema_hint}",
            },
            messages[1],
        ]
        last_error: Optional[Exception] = None
        for attempt in range(2):
            resp = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=self.config.temperature,
            )
            p, c = _usage(resp)
            prompt_tokens += p
            completion_tokens += c
            content = resp.choices[0].message.content or ""
            try:
                parsed = schema.model_validate_json(content)
                mode = "json_fallback" if attempt == 0 else "json_repair"
                return CallOutcome(parsed, mode, prompt_tokens, completion_tokens)
            except ValidationError as exc:
                last_error = exc
                messages = messages + [
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": f"That JSON failed validation:\n{exc}\nReturn the corrected JSON object only.",
                    },
                ]
        raise StructuredOutputError(f"Invalid JSON after repair retry: {last_error}")
