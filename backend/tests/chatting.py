"""Talking to the assistant the way the phone does: send, then follow the event stream."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from restaurant import Browser


@dataclass
class Answer:
    events: list[dict[str, Any]]

    @property
    def text(self) -> str:
        return " ".join(e["text"] for e in self.events if e["kind"] == "text")

    @property
    def kinds(self) -> list[str]:
        return [e["kind"] for e in self.events if e["kind"] != "text"]


async def follow(diner: Browser, after: int = 0) -> AsyncIterator[tuple[int, dict[str, Any]]]:
    """Chat events with their numbers. Ends when the server says that the visit ended."""
    url = f"/api/diner/chat/stream?after={after}"
    async with diner.stream("GET", url) as response:
        assert response.status_code == 200
        number, name = 0, ""
        async for line in response.aiter_lines():
            key, _, value = line.partition(": ")
            if key == "id":
                number = int(value)
            elif key == "event":
                name = value
                if name == "ended":
                    return
            elif key == "data" and name == "chat":
                yield number, json.loads(value)


async def post(diner: Browser, text: str, lang: str = "en") -> int:
    response = await diner.post("/api/diner/chat/messages", json={"text": text, "lang": lang})
    assert response.status_code == 202, response.text
    turn: int = response.json()["turn"]
    return turn


async def until_done(diner: Browser, turn: int) -> Answer:
    events: list[dict[str, Any]] = []
    async with asyncio.timeout(20):
        async for _, event in follow(diner):
            if event.get("turn") != turn:
                continue
            if event["kind"] != "guest":
                events.append(event)
            if event["kind"] in ("done", "failed"):
                break
    return Answer(events)


async def say(diner: Browser, text: str, lang: str = "en") -> Answer:
    return await until_done(diner, await post(diner, text, lang))
