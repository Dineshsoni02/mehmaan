"""A stand-in for the language model that says what a test tells it to say.

It shows what the code around the model does. It says nothing about how well a real model
answers; that is measured by `make eval-model`, which needs a key.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage

from app.ai.model import Ask, OnText, Reply, Role

Step = str | dict[str, Any] | AIMessage | Exception | Callable[[Ask], Any]


def route(skill: str, language: str = "en", *, allergen: bool = False) -> str:
    return json.dumps({"skill": skill, "language": language, "allergen": allergen})


def calls(*wanted: tuple[str, dict[str, Any]], text: str = "") -> AIMessage:
    return AIMessage(
        content=text,
        tool_calls=[
            {"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:12]}"}
            for name, args in wanted
        ],
    )


def results(ask: Ask) -> list[Any]:
    """What the tools have answered so far in this turn, for steps that depend on it."""
    return [
        json.loads(m.text) if m.status == "success" else m.text
        for m in ask.messages
        if isinstance(m, ToolMessage)
    ]


class ScriptedBrain:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.routes: list[Step] = []
        self.steps: list[Step] = []
        self.asked: list[Ask] = []
        self.pause_s = 0.0  # between two words
        self.tokens = (100, 20)

    def will(self, routing: Step | list[Step], *steps: Step) -> ScriptedBrain:
        self.routes += routing if isinstance(routing, list) else [routing]
        self.steps += steps
        return self

    def model_for(self, role: Role) -> str:
        return {"agent": "claude-sonnet-5-6", "router": "claude-haiku-5-5"}[role]

    def asked_as(self, role: Role) -> list[Ask]:
        return [a for a in self.asked if a.role == role]

    async def ask(self, ask: Ask, on_text: OnText | None = None) -> Reply:
        self.asked.append(ask)
        queue = self.routes if ask.role == "router" else self.steps
        assert queue, f"the script has no more {ask.role} answers, but one was asked for"
        step = queue.pop(0)
        if callable(step) and not isinstance(step, AIMessage):
            step = step(ask)
            if asyncio.iscoroutine(step):
                step = await step
        if isinstance(step, Exception):
            raise step
        message = step if isinstance(step, AIMessage) else AIMessage(str(step))
        for word in re.findall(r"\S+\s*", message.text):
            if self.pause_s:
                await asyncio.sleep(self.pause_s)
            if on_text:
                await on_text(word)
        return Reply(message, self.model_for(ask.role), *self.tokens)
