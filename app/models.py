"""Adapters that let any tool-calling model drive the assistant.

`AIEngine` in assistant.py holds all the logic and knows nothing about vendors. An adapter only
keeps the conversation in its vendor's own format and translates tool calls. OpenAI's chat format
is the common standard, so one adapter covers most vendors; Claude has its own.

SDKs are imported on use: the browser demo runs this package without them.
"""

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.config import Settings

log = logging.getLogger(__name__)

TIMEOUT = 60.0


class ModelUnavailable(Exception):
    """The model gave nothing usable. Says nothing about policy coverage."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None when the model wrote invalid JSON


@dataclass(frozen=True)
class ToolOutput:
    id: str
    content: str
    failed: bool = False


@dataclass(frozen=True)
class Turn:
    text: str
    calls: list[ToolCall] = field(default_factory=list)


class Conversation(Protocol):
    def say(self, text: str, schema: dict[str, Any] | None = None) -> Turn:
        """Send a user message. With a schema, the reply's text is JSON in that shape."""
        ...

    def give_results(self, results: list[ToolOutput]) -> Turn: ...


class ChatModel(Protocol):
    def converse(self, system: str, tools: list[ToolSpec]) -> Conversation: ...


@dataclass(frozen=True)
class Provider:
    key_env: str | None  # the vendor's usual variable, used when LLM_API_KEY is not set
    base_url: str | None = None


# Every entry except anthropic speaks OpenAI's chat format.
PROVIDERS = {
    "openai": Provider("OPENAI_API_KEY", "https://api.openai.com/v1"),
    "gemini": Provider(
        "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/"
    ),
    "groq": Provider("GROQ_API_KEY", "https://api.groq.com/openai/v1"),
    "mistral": Provider("MISTRAL_API_KEY", "https://api.mistral.ai/v1"),
    "openrouter": Provider("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
    "ollama": Provider(None, "http://127.0.0.1:11434/v1"),
    "anthropic": Provider("ANTHROPIC_API_KEY"),
    "custom": Provider(None),
}


class OpenAICompatibleModel:
    def __init__(self, model: str, base_url: str, api_key: str, http_client: Any = None) -> None:
        import openai

        self._model = model
        self._client = openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=TIMEOUT,
            max_retries=0 if http_client else 2,
            http_client=http_client,
        )

    def converse(self, system: str, tools: list[ToolSpec]) -> Conversation:
        return _OpenAIConversation(self._client, self._model, system, tools)


class _OpenAIConversation:
    def __init__(self, client: Any, model: str, system: str, tools: list[ToolSpec]) -> None:
        self._client = client
        self._model = model
        self._messages: list[Any] = [{"role": "system", "content": system}]
        self._tools = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.schema,
                },
            }
            for t in tools
        ]

    def say(self, text: str, schema: dict[str, Any] | None = None) -> Turn:
        self._messages.append({"role": "user", "content": text})
        return self._send(schema)

    def give_results(self, results: list[ToolOutput]) -> Turn:
        self._messages += [
            {"role": "tool", "tool_call_id": r.id, "content": r.content} for r in results
        ]
        return self._send()

    def _send(self, schema: dict[str, Any] | None = None) -> Turn:
        import openai

        # Some vendors reject tools and a reply format together.
        extra: dict[str, Any] = {"tools": self._tools}
        if schema:
            json_schema = {"name": "reply", "schema": schema, "strict": True}
            extra = {"response_format": {"type": "json_schema", "json_schema": json_schema}}
        try:
            response = self._client.chat.completions.create(
                model=self._model, messages=self._messages, **extra
            )
        except openai.APIStatusError as e:
            log.error("The model API returned HTTP %s (request %s)", e.status_code, e.request_id)
            raise ModelUnavailable from e
        except openai.APIConnectionError as e:
            log.error("Could not reach the model API: %s", type(e).__name__)
            raise ModelUnavailable from e
        if not response.choices:
            raise ModelUnavailable("empty response")
        choice = response.choices[0]
        if choice.finish_reason in {"length", "content_filter"}:
            log.warning("The model stopped early: %s", choice.finish_reason)
            raise ModelUnavailable(choice.finish_reason)
        # Echo the whole message back: some vendors attach state that they need to see again.
        self._messages.append(choice.message.model_dump(exclude_none=True))
        calls = [
            ToolCall(c.id, c.function.name, json_object(c.function.arguments or "{}"))
            for c in choice.message.tool_calls or []
            if c.type == "function"
        ]
        return Turn(choice.message.content or "", calls)


def json_object(text: str) -> dict[str, Any] | None:
    """The JSON object in `text`, or None if it holds anything else."""
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


class AnthropicModel:
    def __init__(self, model: str, api_key: str | None, http_client: Any = None) -> None:
        import anthropic

        self._model = model
        self._client = anthropic.Anthropic(
            api_key=api_key,
            timeout=TIMEOUT,
            max_retries=0 if http_client else 2,
            http_client=http_client,
        )
        if not (self._client.api_key or self._client.auth_token or self._client.credentials):
            raise ValueError("LLM_PROVIDER=anthropic needs LLM_API_KEY, or run `ant auth login`.")

    def converse(self, system: str, tools: list[ToolSpec]) -> Conversation:
        return _AnthropicConversation(self._client, self._model, system, tools)


class _AnthropicConversation:
    # Models that can decline a request and have a recommended substitute.
    _FALLBACK = ("claude-fable-5", "claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6")

    def __init__(self, client: Any, model: str, system: str, tools: list[ToolSpec]) -> None:
        self._client = client
        self._messages: list[Any] = []
        self._params: dict[str, Any] = {
            "model": model,
            "max_tokens": 16_000,
            "system": system,
            "tools": [
                {"name": t.name, "description": t.description, "input_schema": t.schema}
                for t in tools
            ],
            "cache_control": {"type": "ephemeral"},
        }
        if model.startswith(self._FALLBACK):
            self._params |= {
                "betas": ["server-side-fallback-2026-07-01"],
                "fallbacks": "default",
            }

    def say(self, text: str, schema: dict[str, Any] | None = None) -> Turn:
        self._messages.append({"role": "user", "content": text})
        return self._send(schema)

    def give_results(self, results: list[ToolOutput]) -> Turn:
        content = [
            {
                "type": "tool_result",
                "tool_use_id": r.id,
                "content": r.content,
                "is_error": r.failed,
            }
            for r in results
        ]
        self._messages.append({"role": "user", "content": content})
        return self._send()

    def _send(self, schema: dict[str, Any] | None = None) -> Turn:
        import anthropic

        extra: dict[str, Any] = {}
        if schema:
            reply = {"type": "json_schema", "schema": anthropic.transform_schema(schema)}
            extra = {"output_config": {"format": reply}}
        try:
            response = self._client.beta.messages.create(
                **self._params, **extra, messages=self._messages
            )
        except anthropic.APIStatusError as e:
            log.error("The model API returned HTTP %s (request %s)", e.status_code, e.request_id)
            raise ModelUnavailable from e
        except anthropic.APIConnectionError as e:
            log.error("Could not reach the model API: %s", type(e).__name__)
            raise ModelUnavailable from e
        if response.stop_reason not in {"tool_use", "end_turn"}:
            log.warning("The model stopped early: %s", response.stop_reason)
            raise ModelUnavailable(response.stop_reason)
        self._messages.append({"role": "assistant", "content": response.content})
        text = "".join(b.text for b in response.content if b.type == "text")
        calls = [
            ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else None)
            for b in response.content
            if b.type == "tool_use"
        ]
        return Turn(text, calls)


def build_model(settings: Settings) -> ChatModel | None:
    """The configured model, or None to run without AI. Bad settings fail at startup."""
    if settings.llm_provider == "none":
        return None
    if settings.llm_provider not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER must be none or one of: {', '.join(PROVIDERS)}.")
    provider = PROVIDERS[settings.llm_provider]
    if not settings.llm_model:
        raise ValueError("Set LLM_MODEL to a model name from your provider.")
    key = settings.llm_api_key or (os.getenv(provider.key_env) if provider.key_env else None)
    if settings.llm_provider == "anthropic":
        return AnthropicModel(settings.llm_model, key)
    base_url = settings.llm_base_url or provider.base_url
    if not base_url:
        raise ValueError("LLM_PROVIDER=custom needs LLM_BASE_URL.")
    if not key and provider.key_env:
        raise ValueError(f"LLM_PROVIDER={settings.llm_provider} needs LLM_API_KEY.")
    return OpenAICompatibleModel(settings.llm_model, base_url, key or "not-needed")
