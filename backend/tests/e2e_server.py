"""The API for the browser tests, with a stand-in for the language model.

Everything else is real: the graph, the tools, the checks on what may be said, the database.
The stand-in knows a few fixed conversations, so it proves that the screens and the code
around the model work together. It says nothing about a real model.
"""

from __future__ import annotations

import asyncio
import os
import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import uvicorn
from langchain_core.messages import AIMessage, HumanMessage

from app.ai.model import Ask, ModelError, OnText, Reply, Role
from app.main import create_app
from fake_brain import calls, results, route

NUMBERS = {"one": 1, "two": 2, "three": 3, "ek": 1, "do": 2, "teen": 3, "एक": 1, "दो": 2, "तीन": 3}
DISHES = {
    "butter naan": "Butter naan",
    "बटर नान": "Butter naan",
    "dal makhani": "Dal makhani",
    "दाल मखनी": "Dal makhani",
    "kulfi": "Kulfi",
    "कुल्फ़ी": "Kulfi",
}
WANTED = re.compile(rf"({'|'.join(NUMBERS)})\s+({'|'.join(DISHES)})", re.IGNORECASE)
MARKUP = "<script>window.hacked = 1</script> <img src=x onerror='window.hacked = 1'> <b>Bold</b>."


def _skill(text: str) -> str:
    low = text.lower()
    lang = "hi" if re.search("[\u0900-\u097f]", text) else "en"
    if "person" in low or "waiter" in low:
        return route("person", lang)
    if "table for" in low or "टेबल बुक" in text:
        return route("booking", lang)
    if any(word in low for word in ("cold", "refund", "cancel", "रद्द")):
        return route("support", lang)
    if "president" in low:
        return route("off_topic", lang)
    return route("order" if WANTED.search(text) else "menu", lang, allergen="allerg" in low)


def _answer(ask: Ask, text: str) -> str | AIMessage:
    hindi = bool(re.search("[\u0900-\u097f]", text))
    done = results(ask)
    low = text.lower()
    if "html" in low:
        return MARKUP
    if "cancel" in low or "रद्द" in text:
        return calls(("ask_to_cancel", {"round": 1, "reason": text}))
    if "instead" in low:
        if not done:
            return calls(("search_menu", {"query": "kulfi"}))
        return calls(("ask_for_gift", {"code": done[0]["dishes"][0]["code"], "reason": text}))
    if "table for" in low or "टेबल बुक" in text:
        if not done:
            tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
            wish = {"party_size": 4, "day": tomorrow.isoformat(), "time": "20:00"}
            return calls(("offer_booking", wish))
        return "यह रहा फ़ॉर्म।" if hindi else "Here is the form. Staff will confirm your booking."
    if "cold" in low or "refund" in low:
        kind = "refund" if "refund" in low else "complaint"
        return calls(("report_problem", {"kind": kind, "message": text}))
    if wanted := WANTED.findall(text):
        if not done:
            return calls(*(("search_menu", {"query": DISHES[d.lower()]}) for _, d in wanted))
        if len(done) == len(wanted):
            codes = {x["name"]: x["code"] for found in done for x in found["dishes"]}
            return calls(
                *(
                    (
                        "set_quantity",
                        {"code": codes[DISHES[d.lower()]], "quantity": NUMBERS[n.lower()]},
                    )
                    for n, d in wanted
                )
            )
        return "हो गया। और कुछ चाहिए?" if hindi else "Done. Anything else with that?"
    if not done:
        return calls(("search_menu", {"query": "paneer", "min_spice": 2}))
    if len(done) == 1:
        first = [x["code"] for x in done[0]["dishes"][:2]]
        if "allerg" in low:
            return calls(("allergen_info", {"code": first[0]}))
        return calls(
            ("show_dishes", {"codes": first}),
            text="ये दोनों तीखे हैं और पनीर वाले हैं।" if hindi else "These two are spicy and have paneer.",
        )
    return "मैं इन्हें आपके ऑर्डर में जोड़ सकता हूँ।" if hindi else "I can add one for you, or tap Add."


class RuleBrain:
    def model_for(self, role: Role) -> str:
        return {"agent": "claude-sonnet-5-6", "router": "claude-haiku-5-5"}[role]

    async def ask(self, ask: Ask, on_text: OnText | None = None) -> Reply:
        guest = [m for m in ask.messages if isinstance(m, HumanMessage)][-1].text
        if "please break" in guest:
            # Not "again": one test must not open the circuit breaker of all the others.
            raise ModelError("http_400", again=False)
        step: Any
        if ask.role == "router":
            step = _skill(guest.split("\n")[-1].removeprefix("guest: "))
        else:
            step = _answer(ask, guest)
        message = step if isinstance(step, AIMessage) else AIMessage(step)
        await asyncio.sleep(0.15)  # so the "writing" state is there to be seen
        if on_text:
            for word in re.findall(r"\S+\s*", message.text):
                await on_text(word)
                await asyncio.sleep(0.01)
        return Reply(message, self.model_for(ask.role), 100, 20)


if __name__ == "__main__":
    uvicorn.run(
        create_app(brain=RuleBrain()),
        host="127.0.0.1",
        port=int(os.environ["E2E_API_PORT"]),
        proxy_headers=False,
        timeout_graceful_shutdown=1,
    )
