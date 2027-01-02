"""The Gemini adapter and the key from the start page, against a local stand-in."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from langchain_core.messages import AnyMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from app.ai.graph import Route
from app.ai.model import REST_S, Ask, GeminiBrain, ModelError, connect, with_key
from app.ai.tools import SEE_CART
from app.config import Settings
from conftest import serve
from fake_gemini import GOOD_KEY, SIGNATURE, FakeGemini, call
from restaurant import Restaurant
from test_demo import demo_settings

HERE = {"Origin": "http://localhost:3010"}


@pytest.fixture
def gemini() -> Iterator[FakeGemini]:
    made = FakeGemini()
    made.start()
    yield made
    made.stop()


@pytest.fixture
def keyed(settings: Settings, gemini: FakeGemini) -> Settings:
    return with_key(settings.model_copy(update={"gemini_base_url": gemini.url}), GOOD_KEY)


def test_the_key_decides_the_provider(settings: Settings) -> None:
    assert connect(with_key(settings, "sk-ant-not-a-key")).model_for("agent") == (  # type: ignore[union-attr]
        settings.ai_agent_model
    )
    brain = connect(with_key(settings, "AIza-not-a-key"))
    assert isinstance(brain, GeminiBrain)
    assert connect(settings.model_copy(update={"anthropic_api_key": None})) is None


async def test_a_tool_loop_returns_the_signature(keyed: Settings, gemini: FakeGemini) -> None:
    gemini.answer = lambda _: [{"text": "Let me "}, {"text": "look."}, call("see_cart", {})]
    brain = GeminiBrain(keyed)
    heard: list[str] = []

    async def listen(text: str) -> None:
        heard.append(text)

    question = HumanMessage("my cart?")
    reply = await brain.ask(Ask("agent", "Be kind.", [question], tools=(SEE_CART,)), listen)
    assert "".join(heard) == "Let me look."
    [wanted] = reply.message.tool_calls
    assert (wanted["name"], wanted["args"]) == ("see_cart", {})
    # Thinking is paid for like other output.
    assert (reply.input_tokens, reply.output_tokens, reply.cut_short) == (50, 39, None)
    path, sent = gemini.asked[0]
    assert keyed.gemini_agent_model in path
    assert sent["systemInstruction"]["parts"][0]["text"] == "Be kind."
    assert sent["generationConfig"]["maxOutputTokens"] == keyed.ai_max_output_tokens

    gemini.answer = lambda _: [{"text": "It is empty."}]
    result = ToolMessage("empty", tool_call_id=wanted["id"])
    messages: list[AnyMessage] = [question, reply.message, result]
    again = await brain.ask(Ask("agent", "Be kind.", messages, tools=(SEE_CART,)))
    assert again.message.text == "It is empty."
    assert SIGNATURE in json.dumps(gemini.asked[1][1])


async def test_the_router_gets_json(keyed: Settings) -> None:
    reply = await GeminiBrain(keyed).ask(Ask("router", "Sort.", [HumanMessage("hi")], schema=Route))
    assert Route.model_validate_json(reply.message.text).skill == "menu"


@pytest.mark.parametrize(("finish", "short"), [("SAFETY", "refusal"), ("MAX_TOKENS", "max_tokens")])
async def test_an_answer_that_stops_early_says_why(
    keyed: Settings, gemini: FakeGemini, finish: str, short: str
) -> None:
    gemini.finish = finish
    gemini.answer = lambda _: [{"text": "Well"}]
    reply = await GeminiBrain(keyed).ask(Ask("agent", "x", [HumanMessage("hi")]))
    assert reply.cut_short == short


async def test_failures_are_one_kind_of_error(keyed: Settings, gemini: FakeGemini) -> None:
    ask = Ask("agent", "x", [HumanMessage("hi")])
    brain = GeminiBrain(keyed)
    for code, again in ((429, True), (503, True), (400, False), (403, False)):
        gemini.status = code
        with pytest.raises(ModelError) as caught:
            await brain.ask(ask)
        assert (caught.value.kind, caught.value.again) == (f"http_{code}", again)
    assert len(gemini.asked) == 4, "the library itself must not retry: the guard counts"
    gone = keyed.model_copy(update={"gemini_base_url": "http://127.0.0.1:9"})
    with pytest.raises(ModelError) as caught:
        await GeminiBrain(gone).ask(ask)
    assert caught.value.kind == "connection"


async def test_a_busy_model_is_replaced_for_a_while(
    keyed: Settings, gemini: FakeGemini, monkeypatch: pytest.MonkeyPatch
) -> None:
    gemini.answer = lambda _: [{"text": "Hi."}]
    gemini.busy = {keyed.gemini_agent_model}
    brain = GeminiBrain(keyed)
    ask = Ask("agent", "x", [HumanMessage("hi")])
    with pytest.raises(ModelError) as caught:
        await brain.ask(ask)
    assert caught.value.again, "the guard tries once more, and then it works"
    for _ in range(2):
        assert (await brain.ask(ask)).model == keyed.gemini_router_model
    assert len(gemini.asked) == 3, "the busy model is not asked again and again"

    gemini.busy.add(keyed.gemini_router_model)
    with pytest.raises(ModelError):
        await brain.ask(ask)
    assert (await brain.ask(ask)).model == keyed.gemini_spare_model

    gemini.busy.clear()
    later = time.monotonic() + REST_S + 1
    monkeypatch.setattr("app.ai.model.time.monotonic", lambda: later)
    assert (await brain.ask(ask)).model == keyed.gemini_agent_model


async def test_a_key_from_the_start_page_turns_the_assistant_on(
    rest: Restaurant,
    settings: Settings,
    gemini: FakeGemini,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    file = tmp_path / "key"
    here = demo_settings(
        settings, rest, demo_key_file=str(file), gemini_base_url=gemini.url, anthropic_api_key=None
    )
    async with serve(here) as url:
        rest.base_url = url
        client = rest.browser()
        assert (await client.get("/api/demo")).json()["assistant"] is None

        wrong = f"wrong-key-{uuid.uuid4().hex}"
        answer = await client.put("/api/demo/key", json={"key": wrong}, headers=HERE)
        assert (answer.status_code, answer.json()["code"]) == (422, "key_refused")
        assert wrong not in answer.text
        assert not file.exists()

        phone = {"Origin": "http://192.168.1.20:3010"}
        answer = await client.put("/api/demo/key", json={"key": GOOD_KEY}, headers=phone)
        assert (answer.status_code, answer.json()["code"]) == (403, "only_this_computer")

        answer = await client.put("/api/demo/key", json={"key": f" {GOOD_KEY}\n"}, headers=HERE)
        assert answer.status_code == 204
        shown = await client.get("/api/demo")
        assert shown.json()["assistant"] == here.gemini_agent_model
        assert shown.json()["own_key"] is True
        assert GOOD_KEY not in shown.text
        assert GOOD_KEY.encode() not in file.read_bytes()
        assert file.stat().st_mode & 0o777 == 0o600

    # It is still there after a restart, and gone once it is removed.
    async with serve(here) as url:
        rest.base_url = url
        client = rest.browser()
        assert (await client.get("/api/demo")).json()["assistant"] == here.gemini_agent_model
        assert (await client.delete("/api/demo/key", headers=HERE)).status_code == 204
        found = (await client.get("/api/demo")).json()
        assert (found["assistant"], found["own_key"], file.exists()) == (None, False, False)
    assert GOOD_KEY not in caplog.text
    assert wrong not in caplog.text


async def test_a_saved_key_is_ignored_outside_the_demo(settings: Settings, tmp_path: Path) -> None:
    from app.private import Vault
    from app.routes.demo import saved_key

    file = tmp_path / "key"
    file.write_bytes(Vault(settings.data_key.get_secret_value()).seal(GOOD_KEY))
    off = settings.model_copy(update={"demo_key_file": str(file)})
    assert saved_key(off) is None
    on = off.model_copy(update={"demo_mode": True})
    assert saved_key(on).gemini_api_key == SecretStr(GOOD_KEY)  # type: ignore[union-attr]
    file.write_bytes(b"damaged")
    assert saved_key(on) is None
