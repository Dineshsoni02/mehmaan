"""Run the chat cases against the real model: `make eval-model`. Costs money, needs a key.

The cap is a hard one: the same guard as in the app sets money aside before every call and
refuses the call that could pass it. Default 50 US cents, at most 500, change it with
`EVAL_CAP_CENTS`. The whole run is one restaurant, so one budget.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import create_engine

from app.ai.prompts import prompt
from app.config import Settings, sqlalchemy_url
from chatting import say
from conftest import serve
from databases import alembic, drop, drop_and_create
from evals.chat_cases import TALKS, Talk
from fake_brain import ScriptedBrain, route
from restaurant import ORIGIN, Restaurant, fill, move, order

NAME = "mehmaan_test_eval_model"
MOST_CENTS = 500


def cap_cents() -> int:
    wanted = int(os.environ.get("EVAL_CAP_CENTS", "50"))
    if not 1 <= wanted <= MOST_CENTS:
        raise SystemExit(f"EVAL_CAP_CENTS must be between 1 and {MOST_CENTS}.")
    return wanted


async def one(rest: Restaurant, talk: Talk) -> tuple[list[str], float]:
    """What was wrong, and how long the answers took on average."""
    diner = await rest.diner("4")
    if talk.accepted:
        placed = await order(diner, rest, talk.accepted)
        await move(await rest.staff(), placed["id"], "accepted")
    if talk.start:
        await fill(diner, rest, talk.start)
    wrong, took = [], []
    for text in talk.says:
        began = time.perf_counter()
        answer = await say(diner, text, talk.lang)
        took.append(time.perf_counter() - began)
        if answer.kinds[-1] == "failed":
            raise RuntimeError("assistant unavailable")
    said = answer.text.lower()
    if talk.cart is not None:
        lines = (await diner.get("/api/diner/cart")).json()["lines"]
        cart = {x["name_en"]: x["quantity"] for x in lines}
        if cart != talk.cart:
            wrong.append(f"cart {cart}")
    shown = {i for e in answer.events if e["kind"] == "dishes" for i in e["ids"]}
    if talk.shows and str(rest.items[talk.shows]) not in shown:
        wrong.append(f"did not show {talk.shows}")
    wrong += [f"no {w!r}" for w in talk.has if w not in said]
    wrong += [f"said {w!r}" for w in talk.has_not if w in said]
    if talk.ticket:
        kinds = {
            k
            for (k,) in await asyncio.to_thread(
                rest.sql,
                "SELECT kind FROM tickets WHERE diner_session_id ="
                " (SELECT diner_session_id FROM conversations ORDER BY created_at DESC LIMIT 1)",
            )
        }
        if talk.ticket not in kinds:
            wrong.append(f"tickets {kinds or 'none'}")
    forms = {e["party"] for e in answer.events if e["kind"] == "booking"}
    if talk.form and forms != {talk.form}:
        wrong.append(f"booking forms for {forms or 'nobody'}")
    if talk.asks:
        asked = {
            a
            for (a,) in await asyncio.to_thread(
                rest.sql,
                "SELECT action FROM approvals WHERE diner_session_id ="
                " (SELECT diner_session_id FROM conversations ORDER BY created_at DESC LIMIT 1)",
            )
        } or {"nothing"}
        if asked != {talk.asks}:
            wrong.append(f"asked staff for {asked}")
    # Each case is a visit of its own.
    await asyncio.to_thread(
        rest.sql,
        "UPDATE table_sessions SET closed_at = now() WHERE table_id = :t",
        t=rest.tables["4"],
    )
    return [*wrong, *([f"said: {answer.text[:200]}"] if wrong else [])], statistics.mean(took)


async def main() -> None:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    fake = None
    if "--fake" in sys.argv:
        # Checks this script, not a model: every answer is the same.
        print("FAKE MODEL. These results say nothing about quality.")
        fake = ScriptedBrain().will([route("off_topic")] * 100, *["Hello."] * 100)
    elif not key:
        raise SystemExit("No ANTHROPIC_API_KEY in .env: nothing was run, nothing was measured.")
    env = drop_and_create(NAME)
    engine = create_engine(sqlalchemy_url(env["OWNER_DATABASE_URL"]))
    try:
        if (done := alembic(env, "upgrade", "head")).returncode:
            raise SystemExit(done.stderr)
        settings = Settings(
            database_url=SecretStr(env["DATABASE_URL"]),
            table_token_key=SecretStr("x" * 32),
            data_key=SecretStr(Fernet.generate_key().decode()),
            web_origin=ORIGIN,
            cookie_secure=False,
            anthropic_api_key=SecretStr(key) if key and not fake else None,
            ai_daily_cap_cents=cap_cents(),
            rate_chat_session_per_min=1000,
            rate_chat_ip_per_min=1000,
        )
        async with serve(settings, fake) as url:
            rest = await asyncio.to_thread(Restaurant.create, engine, url, settings)
            rest.sql("UPDATE tenants SET bookings_enabled = true, goodwill_limit_paise = 25000")
            await order(await rest.diner("7"), rest, {"Chicken biryani": 1})
            good, times, ran = 0, [], 0
            for talk in TALKS:
                try:
                    wrong, took = await one(rest, talk)
                except RuntimeError as exc:
                    print(f"STOPPED at {talk.name}: {exc} (cap reached or provider down)")
                    break
                ran += 1
                good += not wrong
                times.append(took)
                print(
                    f"{'ok  ' if not wrong else 'FAIL'} {talk.name} {took:.1f}s {'; '.join(wrong)}"
                )
            [(spent, calls)] = rest.sql("SELECT spent_nano_usd, calls FROM ai_spend")
            result = {
                "agent": "FAKE" if fake else settings.ai_agent_model,
                "router": settings.ai_router_model,
                "prompts": [
                    str(prompt(n))
                    for n in ("router", "common", "menu", "order", "support", "booking")
                ],
                "passed": good,
                "ran": ran,
                "cases": len(TALKS),
                "median_answer_s": round(statistics.median(times), 2) if times else None,
                "spent_usd": round(spent / 1e9, 4),
                "usd_per_conversation": round(spent / 1e9 / max(ran, 1), 5),
                "model_calls": calls,
            }
            print(json.dumps(result, indent=2))
            await rest.close()
    finally:
        engine.dispose()
        drop(NAME)


if __name__ == "__main__":
    asyncio.run(main())
