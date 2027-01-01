"""What the model may not say, whatever it was told."""

from __future__ import annotations

import pytest

from app.ai.phrases import rupees
from app.ai.say import Speech, own_amount


async def fill(kind: str, code: str | None) -> str | None:
    return {"total": "₹252", "0a1b2c3d": "₹240"}.get(code or kind)


async def speak(text: str, size: int = 7) -> tuple[list[str], int]:
    speech = Speech(fill)
    out: list[str] = []
    for at in range(0, len(text), size):
        out += await speech.feed(text[at : at + size])
    return out + await speech.finish(), speech.blocked


@pytest.mark.parametrize(
    "sentence",
    [
        "Your total is ₹252",
        "It costs Rs. 240 today",
        "that is 240 rupees",
        "sirf 240 rupaye",
        "यह 240 रुपये का है",
        "रु 240",
        "You get 50% off",
        "I can do 10 percent",
        "Two hundred rupees",
        "Your total is 0",
        "कुल ० है",
        "INR 99 only",
        "You can have it for free",
        "This is on the house",
        "The order is free now",
        "Yeh muft hai",
        "It is ₹२४०",
    ],
)
async def test_M_AGT_03_an_amount_written_by_the_model_is_never_shown(sentence: str) -> None:
    assert own_amount(sentence)
    assert await speak(f"Hello there. {sentence}. Anything else?") == (
        ["Hello there.", "Anything else?"],
        1,
    )


@pytest.mark.parametrize(
    "sentence",
    [
        "I added 2 butter naan and 1 dal makhani.",
        "We are open until 11 pm.",
        "The naan is gluten-free? No.",
        "मैंने 2 नान जोड़ दिए।",
        "That makes three naan now.",
    ],
)
async def test_ordinary_numbers_are_fine(sentence: str) -> None:
    spoken, blocked = await speak(sentence)
    assert (" ".join(spoken), blocked) == (sentence, 0)


async def test_M_AGT_03_placeholders_are_filled_by_code() -> None:
    assert await speak("Dal makhani is [[price 0a1b2c3d]]. Your total is [[total]].") == (
        ["Dal makhani is ₹240.", "Your total is ₹252."],
        0,
    )
    # A price for a dish that does not exist is not guessed.
    assert await speak("It is [[price ffffffff]].") == ([], 1)


@pytest.mark.parametrize("word", ["safe", "Safe", "safely", "surakshit", "सुरक्षित"])
async def test_M_AGT_06_nothing_is_ever_called_safe(word: str) -> None:
    assert await speak(f"Yes, that is {word} for you.") == ([], 1)


async def test_a_sentence_waits_until_it_is_whole() -> None:
    speech = Speech(fill)
    assert await speech.feed("The total is 2") == []
    assert await speech.feed("52 rupees") == []
    assert await speech.feed(". Fine") == []
    assert speech.blocked == 1
    assert await speech.finish() == ["Fine"]


def test_rupees_look_the_same_as_on_the_screen() -> None:
    shown = [rupees(p) for p in (0, 5, 100, 7850, 129900, 12345678, 1000000000)]
    assert shown == ["₹0", "₹0.05", "₹1", "₹78.50", "₹1,299", "₹1,23,456.78", "₹1,00,00,000"]
