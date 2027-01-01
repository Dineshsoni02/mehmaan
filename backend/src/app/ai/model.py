"""The one door to a language model. Everything else sees only `Brain`.

`ClaudeBrain` is the real one. Tests use a scripted one that lives with the tests, so the
app itself has no way to run on a fake.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import anthropic
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage, AnyMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel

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
