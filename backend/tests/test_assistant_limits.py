"""The assistant when things go wrong: no key, no money, no answer, no connection."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

import httpx
import psycopg
import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.postgres.base import MIGRATIONS
from pydantic import SecretStr

from app.ai.guard import Guard, Unavailable
from app.ai.model import Ask, ClaudeBrain, ModelError
from app.ai.tools import SEE_CART
from app.config import Settings
from app.db import Database
from app.worker import tidy
from chatting import follow, post, say, until_done
from conftest import serve
from databases import TEST_DB
from fake_brain import ScriptedBrain, calls, route
from restaurant import Browser, Restaurant, order


async def status(diner: Browser) -> str:
    result: str = (await diner.get("/api/diner/chat")).json()["assistant"]
    return result


async def can_order(diner: Browser, rest: Restaurant) -> None:
    """The point of every case here: ordering by tap does not notice."""
    assert (await order(diner, rest, {"Dal makhani": 1}))["state"] == "awaiting_staff"


# --- Off, down, out of money -------------------------------------------------


async def test_without_a_key_the_app_runs_and_the_assistant_is_off(
    rest: Restaurant, settings: Settings
) -> None:
    async with serve(settings) as rest.base_url:
        diner, owner = await rest.diner(), await rest.staff("owner")
        assert await status(diner) == "off"
        refused = await diner.post("/api/diner/chat/messages", json={"text": "hello"})
        assert (refused.status_code, refused.json()["code"]) == (503, "assistant_unavailable")
        shown = (await owner.get("/api/staff/assistant")).json()
        assert (shown["enabled"], shown["configured"], shown["status"]) == (True, False, "off")
        assert (await diner.post("/api/diner/chat/person")).status_code == 200
        await can_order(diner, rest)


async def test_M_AI_01_the_owner_switches_it_off_while_it_answers(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    diner, owner, staff = await rest.diner(), await rest.staff("owner"), await rest.staff()
    assert await status(diner) == "on"
    refused = await staff.put("/api/staff/assistant", json={"enabled": False})
    assert refused.status_code == 403, "only the owner"

    async def switch_off(_: Ask) -> Any:
        done = await owner.put("/api/staff/assistant", json={"enabled": False})
        assert done.json()["status"] == "off"
        return calls(("see_cart", {}))

    brain.will(route("order"), switch_off, "This must not be said.")
    answer = await say(diner, "what is in my cart?")
    assert answer.events[-1] == {"kind": "failed", "turn": 1, "code": "unavailable"}
    assert answer.text == ""
    assert await status(diner) == "off"
    await can_order(diner, rest)
    told = "SELECT count(*) FROM stream_events WHERE kind = 'assistant'"
    assert rest.sql(told) == [(1,)], "open phones hear about it"
    await owner.put("/api/staff/assistant", json={"enabled": True})
    brain.reset()
    brain.will(route("menu"), "Back again.")
    assert (await say(diner, "hello?")).text == "Back again."


@pytest.mark.parametrize(
    "failure", [ModelError("http_529", again=True), ModelError("connection", again=True), "slow"]
)
async def test_X_LLM_01_the_provider_fails(
    failure: Any, rest: Restaurant, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    async def slow(_: Ask) -> str:
        await asyncio.sleep(5)
        return "too late"

    model = ScriptedBrain()
    quick = settings.model_copy(update={"ai_call_timeout_s": 0.2})
    async with serve(quick, model) as rest.base_url:
        diner = await rest.diner()
        model.will([slow if failure == "slow" else failure] * 2)
        answer = await say(diner, "hello")
        assert answer.events == [{"kind": "failed", "turn": 1, "code": "unavailable"}]
        assert len(model.asked) == 2, "one retry, not more"
        errors = [x for x in capsys.readouterr().out.splitlines() if "model call failed" in x]
        assert [json.loads(x)["attempt"] for x in errors] == [1, 2]
        # One more failure opens the breaker: nobody waits for a provider that is down.
        model.will([ModelError("http_500", again=False)])
        await say(diner, "hello?")
        assert await status(diner) == "unavailable"
        await can_order(diner, rest)
        state = "SELECT state, error FROM chat_turns ORDER BY number LIMIT 1"
        kind = "timeout" if failure == "slow" else failure.kind
        assert rest.sql(state) == [("failed", kind)]


async def test_X_LLM_02_the_daily_cap(rest: Restaurant, settings: Settings) -> None:
    model = ScriptedBrain()
    model.tokens = (1_000_000, 100_000)  # a dear answer: 2.50 + 1.00 dollars
    capped = settings.model_copy(update={"ai_daily_cap_cents": 100})
    async with serve(capped, model) as rest.base_url:
        diner, owner = await rest.diner(), await rest.staff("owner")
        model.will(route("menu"), "An expensive answer.")
        assert (await say(diner, "hello")).text == "An expensive answer."
        assert await status(diner) == "unavailable"
        refused = await diner.post("/api/diner/chat/messages", json={"text": "again"})
        assert refused.status_code == 503
        assert len(model.asked) == 2
        spent = (await owner.get("/api/staff/assistant")).json()["spent_today_usd_cents"]
        # Router: 1M x 0.10 x 1.25 + 0.1M x 0.50. Agent: 1M x 2 x 1.25 + 0.1M x 10.
        assert spent == pytest.approx(17.5 + 350)
        await can_order(diner, rest)


async def test_X_LLM_02_calls_at_the_same_time_cannot_pass_the_cap(
    rest: Restaurant, settings: Settings
) -> None:
    async def wait(_: Ask) -> str:
        await asyncio.sleep(0.2)
        return "ok"

    model = ScriptedBrain().will([], *[wait] * 20)
    ask = Ask("agent", "x", [HumanMessage("hi")])
    db = Database(settings)
    # One call may cost at most about 4 cents (4000 output tokens), so 10 cents allow two.
    guard = Guard(model, db, settings.model_copy(update={"ai_daily_cap_cents": 10}))
    try:
        outcome = await asyncio.gather(
            *(guard.ask(rest.tenant_id, ask) for _ in range(20)), return_exceptions=True
        )
    finally:
        await db.close()
    refused = [x for x in outcome if isinstance(x, Unavailable)]
    assert {x.reason for x in refused} == {"daily_cap"}
    assert len(model.asked) == 20 - len(refused) == 2
    assert rest.sql("SELECT held_nano_usd FROM ai_spend") == [(0,)]


def test_a_model_without_a_price_is_refused(settings: Settings) -> None:
    with pytest.raises(ValueError, match="no price"):
        Settings(**{**settings.model_dump(), "ai_agent_model": "claude-unknown-9"})


# --- Streams and restarts ----------------------------------------------------


async def test_M_RT_01_a_dropped_stream_goes_on_without_repeating(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    diner = await rest.diner()
    brain.pause_s = 0.03
    words = ("one", "two", "three", "four", "five", "six", "seven")
    sentences = [f"This is sentence {w}." for w in words]
    brain.will(route("menu"), " ".join(sentences))
    turn = await post(diner, "tell me a story about dal")
    seen: list[str] = []
    last = 0
    async with asyncio.timeout(15):
        async for number, event in follow(diner):
            last = number
            if event["kind"] == "text":
                seen.append(event["text"])
                if len(seen) == 2:
                    break  # the phone loses its connection here
        assert seen == sentences[:2]
        async for _, event in follow(diner, last):
            if event["kind"] == "text":
                seen.append(event["text"])
            if event["kind"] == "done":
                break
    assert seen == sentences
    # Opening the chat again later shows the same, once.
    assert (await until_done(diner, turn)).text == " ".join(sentences)


async def test_a_turn_of_a_dead_server_is_ended_and_the_next_one_answered(
    rest: Restaurant, settings: Settings
) -> None:
    """The first server is stopped in the middle of an answer. The second one finds it."""
    stuck = asyncio.Event()

    async def never(_: Ask) -> str:
        stuck.set()
        await asyncio.sleep(60)
        return ""

    first = ScriptedBrain().will(route("menu"), never)
    async with serve(settings, first) as rest.base_url:
        diner = await rest.diner()
        await post(diner, "one")
        await asyncio.wait_for(stuck.wait(), 10)
        second_turn = await post(diner, "two")
    # Nobody gives the lease back when a process dies. Let it run out now instead of waiting.
    await asyncio.to_thread(
        rest.sql, "UPDATE conversations SET busy_until = now() - interval '1 second'"
    )
    await asyncio.to_thread(
        rest.sql, "UPDATE chat_turns SET created_at = now() - interval '1 minute'"
    )
    second = ScriptedBrain().will(route("menu"), "Here I am.")
    async with serve(settings, second) as url:
        diner.base_url = httpx.URL(url)
        answer = await until_done(diner, second_turn)
        assert answer.text == "Here I am."
        failed = (await until_done(diner, 1)).events
        assert failed == [{"kind": "failed", "turn": 1, "code": "interrupted"}]


async def test_the_chat_ends_with_the_visit(rest: Restaurant, brain: ScriptedBrain) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    brain.will(route("menu"), "Hello.")
    await say(diner, "hi")
    await staff.post(f"/api/staff/tables/{rest.tables['4']}/clear")
    async with asyncio.timeout(5):
        assert [e async for _, e in follow_or_refused(diner)] == []
    # The next guest at the table starts with nothing.
    other = await rest.diner()
    assert (await other.get("/api/diner/chat/stream")).status_code == 404


async def follow_or_refused(diner: Browser) -> Any:
    response = await diner.get("/api/diner/chat/stream")
    assert response.status_code == 401
    for number in range(0):
        yield number, {}


# --- Whose conversation --------------------------------------------------------


async def test_X_TEN_05_a_thread_id_is_not_something_a_caller_can_send(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    alice, mallory = await rest.diner("7"), await rest.diner("7")
    brain.will(route("menu"), "Noted.")
    await say(alice, "I am allergic to sesame seeds")
    [(thread, conversation)] = rest.sql("SELECT thread_id, id FROM conversations")
    asked = len(brain.asked)
    for name, value in (("thread_id", thread), ("conversation_id", conversation)):
        body = {"text": "what did I say?", name: str(value)}
        refused = await mallory.post("/api/diner/chat/messages", json=body)
        assert refused.status_code == 422
    assert len(brain.asked) == asked, "refused before the graph is touched"
    # In the address or a header it has no meaning, and Mallory has no chat yet.
    for url in ("/api/diner/chat/stream", f"/api/diner/chat/stream?thread_id={thread}"):
        assert (await mallory.get(url)).status_code == 404
    brain.will(route("menu"), "You said nothing before.")
    await say(mallory, "what did I say?")
    seen = [str(m.content) for a in brain.asked[asked:] for m in a.messages]
    assert not [x for x in seen if "sesame" in x]


async def test_X_TEN_05_the_database_hides_other_restaurants_threads(
    rest: Restaurant, brain: ScriptedBrain, make_restaurant: Any, settings: Settings
) -> None:
    other = await make_restaurant()
    diner = await rest.diner()
    brain.will(route("menu"), "Hello.")
    await say(diner, "a private message")
    [(thread,)] = rest.sql("SELECT thread_id::text FROM conversations")
    url = settings.database_url.get_secret_value()
    count = "SELECT count(*) FROM assistant_memory.checkpoints WHERE thread_id = %s"
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        seen = []
        for tenant in (None, other.tenant_id, rest.tenant_id):
            await conn.execute(
                "SELECT set_config('app.tenant_id', %s, false)", (str(tenant or ""),)
            )
            row = await (await conn.execute(count, (thread,))).fetchone()
            seen.append(bool(row and row[0]))
        assert seen == [False, False, True]
        # And nobody can write into a thread that they do not own.
        await conn.execute("SELECT set_config('app.tenant_id', %s, false)", (str(other.tenant_id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute(
                "INSERT INTO assistant_memory.checkpoints (thread_id, checkpoint_id, checkpoint)"
                " VALUES (%s, 'x', '{}')",
                (thread,),
            )


def test_memory_tables_match_the_library() -> None:
    """If this fails after an upgrade, LangGraph has new steps: add a migration for them."""
    assert len(MIGRATIONS) == 10


async def test_old_chats_are_deleted_with_their_memory(
    rest: Restaurant, brain: ScriptedBrain, settings: Settings, db_env: dict[str, str]
) -> None:
    old, new = await rest.diner("1"), await rest.diner("2")
    brain.will([route("menu")] * 2, "Hello.", "Hello.")
    await say(old, "an old chat")
    await say(new, "a new chat")
    [(thread,)] = rest.sql(
        "SELECT c.thread_id::text FROM conversations c JOIN chat_turns t"
        " ON t.conversation_id = c.id WHERE t.message = 'an old chat'"
    )
    await asyncio.to_thread(
        rest.sql,
        "UPDATE conversations SET created_at = now() - interval '31 days'"
        " WHERE thread_id::text = :t",
        t=thread,
    )
    db = Database(settings)
    try:
        await tidy(db, rest.tenant_id, settings)
    finally:
        await db.close()
    assert rest.sql("SELECT message FROM chat_turns") == [("a new chat",)]
    with psycopg.connect(db_env["ADMIN_DATABASE_URL"].rsplit("/", 1)[0] + f"/{TEST_DB}") as conn:
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            left = conn.execute(
                f"SELECT count(*) FROM assistant_memory.{table} WHERE thread_id = %s",
                (thread,),
            ).fetchone()
            assert left == (0,), table


async def test_old_records_are_deleted_only_when_the_owner_wants_it(
    rest: Restaurant, settings: Settings
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    made = await order(diner, rest, {"Dal makhani": 1})
    rejected = {"to": "rejected", "reason": "other"}
    await staff.post(f"/api/staff/orders/{made['id']}/move", json=rejected)
    await staff.post(f"/api/staff/tables/{rest.tables['4']}/clear")
    await asyncio.to_thread(
        rest.sql, "UPDATE table_sessions SET closed_at = now() - interval '40 days'"
    )
    db = Database(settings)
    try:
        await tidy(db, rest.tenant_id, settings)
        assert rest.sql("SELECT count(*) FROM orders") == [(1,)], "the default keeps them"
        month = settings.model_copy(update={"retain_records_days": 30})
        await tidy(db, rest.tenant_id, month)
        assert rest.sql("SELECT count(*) FROM orders") == [(0,)]
    finally:
        await db.close()


async def test_chat_messages_have_their_own_limit(rest: Restaurant, settings: Settings) -> None:
    model = ScriptedBrain().will([route("off_topic")] * 5)
    few = settings.model_copy(update={"rate_chat_session_per_min": 3})
    async with serve(few, model) as rest.base_url:
        diner = await rest.diner()
        codes = [
            (await diner.post("/api/diner/chat/messages", json={"text": "hi"})).status_code
            for _ in range(4)
        ]
        assert codes == [202, 202, 202, 429]
        long = await diner.post("/api/diner/chat/messages", json={"text": "x" * 501})
        assert long.status_code == 422


def test_nothing_is_sent_to_langsmith() -> None:
    code = (
        "import app.main\nfrom langsmith.utils import tracing_is_enabled\n"
        "raise SystemExit(1 if tracing_is_enabled() else 0)"
    )
    env = {**os.environ, "LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true"}
    done = subprocess.run([sys.executable, "-c", code], env=env, check=False, timeout=60)
    assert done.returncode == 0


# --- The real adapter, against a local stand-in for the provider ----------------


class Provider:
    """Answers like api.anthropic.com would, from this process. Records what it was sent."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.status = 200
        self.usage = {"input_tokens": 50, "output_tokens": 9}
        self.events: list[dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers["content-length"])
                outer.requests.append(json.loads(self.rfile.read(size)))
                self.send_response(outer.status)
                if outer.status != 200:
                    body = json.dumps(
                        {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}
                    ).encode()
                    self.send_header("content-type", "application/json")
                else:
                    body = "".join(
                        f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in outer.events
                    ).encode()
                    self.send_header("content-type", "text/event-stream")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def will_stream(self, blocks: list[dict[str, Any]], stop: str) -> None:
        usage = {"input_tokens": 50, "output_tokens": 1}
        message: dict[str, Any] = {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-6",
            "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage,
        }  # fmt: skip
        self.events = [{"type": "message_start", "message": message}]
        for n, block in enumerate(blocks):
            start = {"type": "content_block_start", "index": n}
            delta = {"type": "content_block_delta", "index": n}
            if block["type"] == "text":
                self.events.append({**start, "content_block": {"type": "text", "text": ""}})
                for piece in block["pieces"]:
                    change = {"type": "text_delta", "text": piece}
                    self.events.append({**delta, "delta": change})
            else:
                tool = {"type": "tool_use", "id": "toolu_1", "name": block["name"], "input": {}}
                self.events.append({**start, "content_block": tool})
                change = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
                self.events.append({**delta, "delta": change})
            self.events.append({"type": "content_block_stop", "index": n})
        end = {"stop_reason": stop, "stop_sequence": None}
        self.events.append({"type": "message_delta", "delta": end, "usage": self.usage})
        self.events.append({"type": "message_stop"})


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Any:
    made = Provider()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", made.url)
    yield made
    made.server.shutdown()
    made.server.server_close()


@pytest.fixture
def claude(settings: Settings, provider: Provider) -> ClaudeBrain:
    fake_key = SecretStr(f"not-a-key-{uuid.uuid4().hex}")
    return ClaudeBrain(settings.model_copy(update={"anthropic_api_key": fake_key}))


async def test_the_adapter_streams_text_and_tool_calls(
    claude: ClaudeBrain, provider: Provider
) -> None:
    provider.will_stream(
        [{"type": "text", "pieces": ["Let me ", "look."]},
         {"type": "tool_use", "name": "see_cart", "input": {}}],
        "tool_use",
    )  # fmt: skip
    heard: list[str] = []

    async def listen(text: str) -> None:
        heard.append(text)

    ask = Ask("agent", "Be kind.", [HumanMessage("my cart?")], tools=(SEE_CART,))
    reply = await claude.ask(ask, listen)
    assert "".join(heard) == "Let me look."
    assert [(c["name"], c["args"]) for c in reply.message.tool_calls] == [("see_cart", {})]
    assert (reply.input_tokens, reply.output_tokens, reply.cut_short) == (50, 9, None)
    [sent] = provider.requests
    assert sent["model"] == "claude-sonnet-5-6"
    assert [t["name"] for t in sent["tools"]] == ["see_cart"]
    # These make current models answer with an error.
    assert not {"temperature", "top_p", "top_k"} & set(sent)
    assert sent.get("tool_choice", {"type": "auto"})["type"] == "auto"


async def test_input_tokens_that_are_not_reported_count_as_the_most_possible(
    claude: ClaudeBrain, provider: Provider
) -> None:
    provider.usage = {"output_tokens": 9}
    provider.will_stream([{"type": "text", "pieces": ["Hi."]}], "end_turn")
    ask = Ask("agent", "x" * 400, [HumanMessage("hi")])
    assert (await claude.ask(ask)).input_tokens == ask.size_bytes() > 400


async def test_the_adapter_reports_failures_as_one_kind_of_error(
    claude: ClaudeBrain, provider: Provider
) -> None:
    ask = Ask("agent", "x", [HumanMessage("hi")])
    for code, again in ((529, True), (401, False)):
        provider.status = code
        with pytest.raises(ModelError) as caught:
            await claude.ask(ask)
        assert (caught.value.kind, caught.value.again) == (f"http_{code}", again)
    assert len(provider.requests) == 2, "the library itself must not retry: the guard counts"
    provider.server.shutdown()
    provider.server.server_close()
    with pytest.raises(ModelError) as caught:
        await claude.ask(ask)
    assert caught.value.kind == "connection"
