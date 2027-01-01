"""The assistant on a diner's phone. No address here contains a conversation or thread ID:
the conversation is the one that belongs to the session cookie."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, select
from starlette.background import BackgroundTask

from app.ai.chat import add_event, chat_key, own_conversation, start_conversation
from app.ai.guard import Guard
from app.ai.runner import Runner
from app.db import Database
from app.deps import (
    DINER_COOKIE,
    DbDep,
    DinerTx,
    LimiterDep,
    SettingsDep,
    client_ip,
    find_diner,
)
from app.errors import AppError, unauthorized
from app.events import Hub
from app.models import ChatEvent, ChatTurn, Conversation
from app.routes.board import Cursor, LastEventId, resume_from, sse
from app.security import CookieToken
from app.tickets import open_ticket

router = APIRouter(prefix="/api/diner/chat", tags=["chat"])
MAX_WAITING = 3


class ChatStatus(BaseModel):
    # off: not offered here. unavailable: normally there, not now.
    assistant: Literal["on", "off", "unavailable"]


@router.get("")
async def status(tx: DinerTx, request: Request) -> ChatStatus:
    guard: Guard = request.app.state.guard
    return ChatStatus(assistant=await guard.status(tx.tenant_id))


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    lang: Literal["en", "hi"] = "en"


class MessageOut(BaseModel):
    turn: int


@router.post("/messages", status_code=202)
async def send(
    body: MessageIn, tx: DinerTx, request: Request, settings: SettingsDep, limiter: LimiterDep
) -> JSONResponse:
    limiter.check(f"chat:{tx.session.id}", settings.rate_chat_session_per_min)
    limiter.check(f"chat-ip:{client_ip(request)}", settings.rate_chat_ip_per_min)
    guard: Guard = request.app.state.guard
    if await guard.status(tx.tenant_id) != "on":
        raise AppError(503, "assistant_unavailable", "The assistant is not available now.")
    talk = await start_conversation(tx.db, tx.tenant_id, tx.session.id, tx.table_session.id)
    last, waiting = (
        await tx.db.execute(
            select(
                func.coalesce(func.max(ChatTurn.number), 0),
                func.count().filter(ChatTurn.state == "queued"),
            ).where(ChatTurn.tenant_id == tx.tenant_id, ChatTurn.conversation_id == talk.id)
        )
    ).one()
    if waiting >= MAX_WAITING:
        raise AppError(429, "slow_down", "One moment, please.", retry_after_s=5)
    turn = ChatTurn(
        tenant_id=tx.tenant_id,
        conversation_id=talk.id,
        number=last + 1,
        message=body.text,
        lang=body.lang,
    )
    tx.db.add(turn)
    await tx.db.flush()
    await add_event(tx.db, tx.tenant_id, talk.id, "guest", turn=turn.number, text=body.text)
    response = await tx.reply(MessageOut(turn=turn.number), 202)
    runner: Runner = request.app.state.runner
    # Runs after the response, and so after the commit.
    response.background = BackgroundTask(_kick, runner, tx.tenant_id, talk.id)
    return response


async def _kick(runner: Runner, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    runner.kick(tenant_id, conversation_id)


@router.post("/person")
async def person(tx: DinerTx) -> JSONResponse:
    """The button. Needs no model, so it also works when the assistant is off."""
    new = await open_ticket(
        tx.db,
        tx.tenant_id,
        table_session_id=tx.table_session.id,
        diner_session_id=tx.session.id,
        kind="person",
    )
    return await tx.reply({"told": True, "new": new})


@router.get("/stream")
async def chat_stream(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    after: Cursor = None,
    last_event_id: LastEventId = None,
) -> StreamingResponse:
    """The whole chat as events, from the first one or from where the phone stopped."""
    token = CookieToken.parse(request.cookies.get(DINER_COOKIE))
    if token is None:
        raise unauthorized("scan_required", "Scan the code on your table.")
    async with db.tenant_tx(token.tenant_id) as s:
        found = await find_diner(s, token)
        if found is None:
            raise unauthorized("session_ended", "This visit has ended. Scan the code again.")
        talk = await own_conversation(s, token.tenant_id, found[0].id)
    hub: Hub = request.app.state.hub
    key = f"chat-stream:{token.hash.hex()}"
    hub.check_room(key)
    if talk is None:
        # Nothing said yet. The screen opens the stream again after the first message.
        raise AppError(404, "no_chat", "Nothing has been said yet.")
    return sse(
        _events(
            db, hub, token, talk, key, resume_from(after, last_event_id), settings.stream_beat_s
        )
    )


async def _events(
    db: Database,
    hub: Hub,
    token: CookieToken,
    talk: Conversation,
    session_key: str,
    after: int,
    beat_s: float,
) -> AsyncIterator[str]:
    with hub.listening(chat_key(talk.id), session_key) as wake:
        yield "retry: 1000\n\n"
        while True:
            wake.clear()
            async with db.tenant_tx(token.tenant_id) as s:
                if await find_diner(s, token) is None:
                    yield "event: ended\ndata: {}\n\n"
                    return
                rows = (
                    await s.scalars(
                        select(ChatEvent)
                        .where(
                            ChatEvent.tenant_id == token.tenant_id,
                            ChatEvent.conversation_id == talk.id,
                            ChatEvent.seq > after,
                        )
                        .order_by(ChatEvent.seq)
                        .limit(500)
                    )
                ).all()
            for row in rows:
                after = row.seq
                data = json.dumps({"kind": row.kind, **row.data}, ensure_ascii=False)
                yield f"id: {after}\nevent: chat\ndata: {data}\n\n"
            if len(rows) == 500:
                continue
            if not rows:
                yield "event: beat\ndata: {}\n\n"
            with suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), timeout=beat_s)
