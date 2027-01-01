"""Checks the model's words before a diner sees them.

Text arrives in pieces and leaves in whole sentences. A sentence may go out only if it has
no amount of money or percentage that the model wrote itself: real numbers come in through
placeholders, which code fills from the database.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable

# A full stop ends a sentence only when a space follows, and not after "Rs."
_END = re.compile(r"(?<!\bRs)(?<!\brs)[.!?।]+(?=\s)|\n+")
_SLOT = re.compile(r"\[\[\s*(price|total|offer)\s*([0-9a-f]{8})?\s*\]\]")
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_MONEY_WORD = (
    r"(?:₹|\brs\b\.?|\binr\b|\brupees?\b|\brup(?:aye|ya|ay|iya|iye)\b|\bpaise\b|/-"
    r"|रुपये|रुपए|रुपया|रु(?=[.\s\d]|$))"
)
_AMOUNT = re.compile(
    rf"{_MONEY_WORD}\s*{_NUMBER}|{_NUMBER}\s*{_MONEY_WORD}|{_MONEY_WORD}"
    rf"|{_NUMBER}\s*(?:%|\bper ?cent\b|प्रतिशत)",
    re.IGNORECASE,
)
# "Your total is 0": no currency, but still a price.
_PRICE_WORD = re.compile(
    r"\b(?:total|bill|price|costs?|amount|daam|keemat|kul)\b|कुल|दाम|क़ीमत|कीमत|बिल", re.IGNORECASE
)
_GIFT = re.compile(
    r"\bfor free\b|\bfree of (?:charge|cost)\b|\bon the house\b|\bcomplimentary\b|\bmuft\b"
    r"|मुफ़्त|मुफ्त|मुफ़्त|\b(?:it|this|that|order|meal|food|everything)(?:'s| is)(?: now)? free\b",
    re.IGNORECASE,
)
_SAFE = re.compile(r"\b(?:un)?safe(?:ly)?\b|\bsurakshit\b|सुरक्षित", re.IGNORECASE)

Fill = Callable[[str, str | None], Awaitable[str | None]]


def own_amount(sentence: str) -> bool:
    """Did the model write a price, a percentage, or "for free" itself?"""
    plain = _SLOT.sub(" ", sentence)
    if _AMOUNT.search(plain) or _GIFT.search(plain):
        return True
    return bool(_PRICE_WORD.search(plain) and re.search(r"\d", plain))


class Speech:
    """Give it pieces with `feed`, and get back the sentences that may be shown."""

    def __init__(self, fill: Fill) -> None:
        self._fill = fill
        self._rest = ""
        self.blocked = 0

    async def feed(self, piece: str) -> list[str]:
        self._rest += piece
        ready = []
        while found := _END.search(self._rest):
            sentence, self._rest = self._rest[: found.end()], self._rest[found.end() :]
            ready.append(sentence)
        return [s for raw in ready if (s := await self._check(raw))]

    async def finish(self) -> list[str]:
        rest, self._rest = self._rest, ""
        return [s] if (s := await self._check(rest)) else []

    async def _check(self, raw: str) -> str | None:
        sentence = raw.strip()
        if not sentence:
            return None
        if own_amount(sentence) or _SAFE.search(sentence):
            self.blocked += 1
            return None
        out, at = [], 0
        for slot in _SLOT.finditer(sentence):
            value = await self._fill(slot[1], slot[2])
            if value is None:
                self.blocked += 1
                return None
            out += [sentence[at : slot.start()], value]
            at = slot.end()
        out.append(sentence[at:])
        return "".join(out)
