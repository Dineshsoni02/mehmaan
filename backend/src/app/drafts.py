"""Texts for the owner to read, change and copy. Nothing in this app sends them.

With the assistant on, a model may write one. It sees the restaurant's name, the kind of
guest and whether there is an offer: no guest, no name, no number. What the offer is worth
and until when comes from code, and so does the line about how to stop the messages.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, ConfigDict, ValidationError

from app.ai.guard import Guard
from app.ai.model import Ask
from app.ai.prompts import prompt
from app.ai.say import own_amount
from app.models import Offer, Tenant
from app.segments import Segment

MAX_BODY = 600
SLOT = "[[offer]]"

TEMPLATES: dict[Segment, tuple[str, str]] = {
    "new": (
        "Thank you for your visit to {r}. We hope to see you again soon.",
        "{r} में आने के लिए धन्यवाद। उम्मीद है, जल्दी फिर मिलेंगे।",
    ),
    "regular": (
        "It is always good to see you at {r}. Thank you for coming back.",
        "{r} में आपसे मिलकर हमेशा अच्छा लगता है। बार-बार आने के लिए धन्यवाद।",
    ),
    "lapsed": (
        "We have not seen you at {r} for a while. Your table is waiting.",
        "{r} में आपसे मिले काफ़ी दिन हो गए। आपकी टेबल इंतज़ार कर रही है।",
    ),
    "high_value": (
        "Thank you for the many meals you have shared with us at {r}.",
        "{r} में हमारे साथ इतनी बार खाना खाने के लिए धन्यवाद।",
    ),
}
WITH_OFFER = (f"For you: {SLOT}.", f"आपके लिए: {SLOT}।")
STOP = (
    'To stop these messages, tell us, or open "Your details" on our menu.',
    "ये संदेश बंद करने के लिए हमें बताएँ, या हमारे मेन्यू में “आपकी जानकारी” खोलें।",
)
MONTHS_HI = [
    "जनवरी",
    "फ़रवरी",
    "मार्च",
    "अप्रैल",
    "मई",
    "जून",
    "जुलाई",
    "अगस्त",
    "सितंबर",
    "अक्टूबर",
    "नवंबर",
    "दिसंबर",
]


class Words(BaseModel):
    model_config = ConfigDict(extra="forbid")

    en: str
    hi: str


class BadDraftError(Exception):
    """The model wrote something that code may not pass on."""


def offer_words(offer: Offer, zone: str) -> tuple[str, str]:
    end: datetime = offer.ends_at.astimezone(ZoneInfo(zone))
    return (
        f"{offer.name_en}, until {end.day} {end:%B %Y}",
        f"{offer.name_hi}, {end.day} {MONTHS_HI[end.month - 1]} {end.year} तक",
    )


def _finish(words: tuple[str, str], offer: Offer | None, zone: str) -> tuple[str, str]:
    deal = offer_words(offer, zone) if offer else ("", "")
    done = [f"{w.replace(SLOT, d)}\n\n{s}" for w, d, s in zip(words, deal, STOP, strict=True)]
    return done[0], done[1]


def from_template(tenant: Tenant, segment: Segment, offer: Offer | None) -> tuple[str, str]:
    names = (tenant.name_en, tenant.name_hi or tenant.name_en)
    texts = [t.format(r=n) for t, n in zip(TEMPLATES[segment], names, strict=True)]
    if offer:
        texts = [f"{t} {w}" for t, w in zip(texts, WITH_OFFER, strict=True)]
    return _finish((texts[0], texts[1]), offer, tenant.timezone)


def _check(text: str, *, offer: bool) -> str:
    plain = text.strip()
    rest = plain.replace(SLOT, " ")
    if (
        not plain
        or len(plain) > MAX_BODY - 200
        or plain.count(SLOT) != (1 if offer else 0)
        or "[[" in rest
        or re.search(r"\d", rest)
        or own_amount(rest)
    ):
        raise BadDraftError
    return plain


async def from_assistant(
    guard: Guard, tenant_id: uuid.UUID, tenant: Tenant, segment: Segment, offer: Offer | None
) -> tuple[str, str]:
    """Raises `Unavailable` or `BadDraftError`. Counts against the daily cap like a chat."""
    facts = {
        "restaurant_en": tenant.name_en,
        "restaurant_hi": tenant.name_hi or tenant.name_en,
        "guests": segment,
        "offer": offer is not None,
    }
    ask = Ask(
        "agent",
        prompt("draft").text,
        [HumanMessage(json.dumps(facts, ensure_ascii=False))],
        schema=Words,
    )
    reply, _ = await guard.ask(tenant_id, ask)
    # A restaurant may have a number in its name, and that is no promise.
    hide = [n for n in (tenant.name_en, tenant.name_hi) if n]
    try:
        words = Words.model_validate_json(reply.message.text)
    except ValidationError as exc:
        raise BadDraftError from exc
    for text in (words.en, words.hi):
        bare = text
        for name in hide:
            bare = bare.replace(name, "")
        _check(bare, offer=offer is not None)
    return _finish((words.en.strip(), words.hi.strip()), offer, tenant.timezone)
