"""The one door to a language model. Everything else sees only `Brain`.

`ClaudeBrain` and `GeminiBrain` are the real ones; the key decides which. Tests use a
scripted one that lives with the tests, so the app itself has no way to run on a fake.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import anthropic
import httpx
import httpx2
from google.genai.errors import APIError
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage, AnyMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError
from pydantic import BaseModel, SecretStr

from app.config import Settings

Role = Literal["router", "agent"]
OnText = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class Ask:
    role: Role
    system: str
    messages: Sequence[AnyMessage]
    tools: Sequence[BaseTool] = ()
    # Ask for JSON of this shape instead of text. The caller still validates it.
    schema: type[BaseModel] | None = None

    def size_bytes(self) -> int:
        """Never less than the number of tokens: a token is at least one byte."""
        tools = [convert_to_openai_tool(t) for t in self.tools]
        schema = self.schema.model_json_schema() if self.schema else None
        rest = json.dumps([tools, schema], ensure_ascii=False)
        said = json.dumps([m.model_dump() for m in self.messages], ensure_ascii=False, default=str)
        return sum(len(part.encode()) for part in (self.system, rest, said))


@dataclass(frozen=True)
class Reply:
    message: AIMessage
    model: str
    input_tokens: int
    output_tokens: int
    # Why it stopped early: "refusal", "max_tokens", "schema_enforcement_failed". None: normal.
    cut_short: str | None = field(default=None)


class Brain(Protocol):
    def model_for(self, role: Role) -> str: ...

    async def ask(self, ask: Ask, on_text: OnText | None = None) -> Reply: ...


class ModelError(Exception):
    """The provider failed. `again`: a second try could work."""

    def __init__(self, kind: str, *, again: bool) -> None:
        super().__init__(kind)
        self.kind = kind
        self.again = again


class ClaudeBrain:
    """Anthropic's API through LangChain.

    What these models need, from the provider's documentation of December 2026: no sampling
    settings, no forced tool choice, thinking cannot be switched off (so effort is low), and
    the thinking blocks of a reply go back unchanged while a tool loop runs.
    """

    def __init__(self, settings: Settings, *, base_url: str | None = None) -> None:
        if settings.anthropic_api_key is None:
            raise ValueError("no API key")
        self._models = {
            "router": settings.ai_router_model,
            "agent": settings.ai_agent_model,
        }
        options: dict[str, Any] = {"base_url": base_url} if base_url else {}
        self._chat = {
            role: ChatAnthropic(
                model=model,
                api_key=settings.anthropic_api_key,
                max_tokens=settings.ai_max_output_tokens,
                timeout=settings.ai_call_timeout_s,
                max_retries=0,  # `Guard` retries, so that every try is counted and paid for
                effort="low",
                stream_usage=True,
                **options,
            )
            for role, model in self._models.items()
        }

    def model_for(self, role: Role) -> str:
        return self._models[role]

    async def ask(self, ask: Ask, on_text: OnText | None = None) -> Reply:
        model: Runnable[LanguageModelInput, AIMessage] = self._chat[ask.role]
        if ask.tools:
            model = self._chat[ask.role].bind_tools(ask.tools)
        elif ask.schema:
            shape = {"type": "json_schema", "schema": ask.schema.model_json_schema()}
            model = self._chat[ask.role].bind(output_config={"format": shape, "effort": "low"})
        # The system text is the same for every step of a turn, and holds the menu when that
        # is small, so it is worth caching.
        system = SystemMessage(
            [{"type": "text", "text": ask.system, "cache_control": {"type": "ephemeral"}}]
        )
        whole: Any = None
        try:
            async for chunk in model.astream([system, *ask.messages]):
                whole = chunk if whole is None else whole + chunk
                if on_text and (text := chunk.text):
                    await on_text(text)
        except anthropic.APITimeoutError as exc:
            raise ModelError("timeout", again=True) from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError("connection", again=True) from exc
        except anthropic.APIStatusError as exc:
            busy = exc.status_code in (408, 409, 429) or exc.status_code >= 500
            raise ModelError(f"http_{exc.status_code}", again=busy) from exc
        if whole is None:
            raise ModelError("empty", again=True)
        usage = whole.usage_metadata or {}
        stop = whole.response_metadata.get("stop_reason")
        message = AIMessage(
            content=whole.content,
            tool_calls=whole.tool_calls,
            invalid_tool_calls=whole.invalid_tool_calls,
            id=whole.id,
        )
        return Reply(
            message=message,
            model=self.model_for(ask.role),
            # The provider may leave the input out of its last event. Then the upper bound
            # counts: a cap that sees nothing is no cap.
            input_tokens=usage.get("input_tokens") or ask.size_bytes(),
            output_tokens=usage.get("output_tokens", 0),
            cut_short=None if stop in ("end_turn", "tool_use", "stop_sequence") else str(stop),
        )


# Why Gemini stops when its own rules forbid an answer.
BLOCKED = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}


# So long a model that was overloaded is left alone. Google can take ten seconds or more to
# say so, and a guest should not wait for that again and again.
REST_S = 300.0


class GeminiBrain:
    """Google's Gemini API through LangChain.

    A tool call comes with a signature that must go back unchanged while a tool loop runs,
    or the next call is refused. LangChain keeps it in `additional_kwargs`.

    Google answers 503 or 429 quite often when a model is busy, for minutes. Then a smaller
    model takes over: a simpler answer is better for a guest than none. It costs less, so
    what `Guard` set aside is enough.
    """

    def __init__(self, settings: Settings) -> None:
        if settings.gemini_api_key is None:
            raise ValueError("no API key")
        self._models = {
            "router": settings.gemini_router_model,
            "agent": settings.gemini_agent_model,
        }
        self._spare = {
            settings.gemini_agent_model: settings.gemini_router_model,
            settings.gemini_router_model: settings.gemini_spare_model,
        }
        self._busy_until: dict[str, float] = {}
        self._chat = {
            model: ChatGoogleGenerativeAI(
                model=model,
                api_key=settings.gemini_api_key,
                base_url=settings.gemini_base_url,
                use_interactions_api=False,  # a newer API, with other messages
                vertexai=False,  # never another Google service because of the environment
                max_output_tokens=settings.ai_max_output_tokens,
                timeout=settings.ai_call_timeout_s,
                max_retries=1,  # one try: `Guard` retries. 0 would mean Google's default of 5.
                thinking_level="low",
            )
            for model in {*self._models.values(), *self._spare.values()}
        }

    def model_for(self, role: Role) -> str:
        return self._models[role]

    def _pick(self, role: Role) -> str:
        name, now = self._models[role], time.monotonic()
        while self._busy_until.get(name, 0) > now and name in self._spare:
            name = self._spare[name]
        return name

    async def ask(self, ask: Ask, on_text: OnText | None = None) -> Reply:
        name = self._pick(ask.role)
        chat = self._chat[name]
        model: Runnable[LanguageModelInput, AIMessage] = chat
        if ask.tools:
            model = chat.bind_tools(ask.tools)
        elif ask.schema:
            model = chat.bind(
                response_mime_type="application/json",
                response_json_schema=ask.schema.model_json_schema(),
            )
        whole: Any = None
        try:
            async for chunk in model.astream([SystemMessage(ask.system), *ask.messages]):
                whole = chunk if whole is None else whole + chunk
                if on_text and (text := chunk.text):
                    await on_text(text)
        except (APIError, ChatGoogleGenerativeAIError) as exc:
            # LangChain wraps some of Google's errors; the status is in the original.
            cause = exc if isinstance(exc, APIError) else exc.__cause__
            if not isinstance(cause, APIError):
                raise ModelError("provider", again=False) from exc
            busy = cause.code in (408, 409, 429) or cause.code >= 500
            if cause.code in (429, 500, 503):
                self._busy_until[name] = time.monotonic() + REST_S
            raise ModelError(f"http_{cause.code}", again=busy) from exc
        except httpx2.TimeoutException as exc:
            raise ModelError("timeout", again=True) from exc
        except httpx2.TransportError as exc:
            raise ModelError("connection", again=True) from exc
        if whole is None:
            raise ModelError("empty", again=True)
        usage = whole.usage_metadata or {}
        stop = str(whole.response_metadata.get("finish_reason") or "BLOCKLIST").upper()
        early = "refusal" if stop in BLOCKED else stop.lower()
        return Reply(
            message=AIMessage(
                content=whole.content,
                tool_calls=whole.tool_calls,
                invalid_tool_calls=whole.invalid_tool_calls,
                additional_kwargs=whole.additional_kwargs,
                id=whole.id,
            ),
            model=name,
            input_tokens=usage.get("input_tokens") or ask.size_bytes(),
            output_tokens=usage.get("output_tokens", 0),
            cut_short=None if stop == "STOP" else early,
        )


def connect(settings: Settings) -> Brain | None:
    """The model that there is a key for, or none."""
    if settings.anthropic_api_key:
        return ClaudeBrain(settings, base_url=settings.anthropic_base_url)
    return GeminiBrain(settings) if settings.gemini_api_key else None


def with_key(settings: Settings, key: str) -> Settings:
    """Anthropic's keys say so themselves; every other key is taken for a Gemini key."""
    mine = key.startswith("sk-ant-")
    return settings.model_copy(
        update={
            "anthropic_api_key": SecretStr(key) if mine else None,
            "gemini_api_key": None if mine else SecretStr(key),
        }
    )


KeyProblem = Literal["key_refused", "key_without_model", "provider_unreachable"]


async def check_key(settings: Settings) -> KeyProblem | None:
    """Asks the provider about the two models. That costs nothing."""
    if settings.anthropic_api_key:
        url = f"{settings.anthropic_base_url}/v1/models/"
        models = (settings.ai_agent_model, settings.ai_router_model)
        key = settings.anthropic_api_key.get_secret_value()
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    elif settings.gemini_api_key:
        url = f"{settings.gemini_base_url}/v1beta/models/"
        models = (settings.gemini_agent_model, settings.gemini_router_model)
        headers = {"x-goog-api-key": settings.gemini_api_key.get_secret_value()}
    else:
        return "key_refused"
    try:
        async with httpx.AsyncClient(timeout=4, headers=headers) as client:
            for model in models:
                status = (await client.get(url + model)).status_code
                if status == 404:
                    return "key_without_model"
                if status >= 500:
                    return "provider_unreachable"
                if status not in (200, 429):  # 429: a good key that is busy
                    return "key_refused"
    except httpx.HTTPError:
        return "provider_unreachable"
    return None
