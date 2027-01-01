"""What guests might type, and which dishes would be a right answer.

An answer is a rule, not a list, so that the same case works on a menu of any size. The
`tune` half was used while the search was being built; only the `test` half is reported as
the result. All of them were written by the author of the search, not by guests: real
messages will be harder.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.seed_data import Item

Rule = Callable[[Item], bool]


def name(*words: str) -> Rule:
    return lambda d: any(w in f"{d.en} {d.roman}".lower() for w in words)


def both(*rules: Rule) -> Rule:
    return lambda d: all(r(d) for r in rules)


def spicy(least: int) -> Rule:
    return lambda d: d.spice >= least


def mild(d: Item) -> bool:
    return d.spice <= 1


def meatless(d: Item) -> bool:
    return d.diet in ("veg", "vegan")


sweet = name("gulab", "kheer", "kulfi", "lassi")
bread = name("roti", "naan", "paratha")
drink = name("lassi", "chai", "soda")
chicken = name("chicken", "murgh")
fish = name("fish", "prawn", "machhli")


@dataclass(frozen=True)
class Case:
    text: str
    lang: str
    want: Rule
    part: str


def _cases(part: str, rows: list[tuple[str, str, Rule]]) -> list[Case]:
    return [Case(text, lang, want, part) for text, lang, want in rows]


CASES = _cases(
    "tune",
    [
        ("paneer tikka", "en", name("paneer tikka")),
        ("dal makhani", "en", name("dal makhani")),
        ("something sweet", "en", sweet),
        ("spicy chicken", "en", both(chicken, spicy(2))),
        ("bread without garlic", "en", both(bread, lambda d: "garlic" not in d.en.lower())),
        ("vegetarian kebab", "en", name("hara bhara")),
        ("black lentils", "en", name("dal makhani")),
        ("a cold drink", "en", drink),
        ("eggplant", "en", name("baingan")),
        ("lamb curry", "en", name("mutton", "keema")),
        ("पनीर टिक्का", "hi", name("paneer tikka")),
        ("कुछ मीठा", "hi", sweet),
        ("चिकन बिरयानी", "hi", name("chicken biryani")),
        ("तीखा पनीर", "hi", both(name("paneer"), spicy(2))),
        ("मछली", "hi", fish),
        ("रोटी", "hi", bread),
        ("पालक", "hi", name("palak", "hara bhara")),
        ("पीली दाल", "hi", name("dal tadka")),
        ("kuch spicy paneer wala", "hinglish", both(name("paneer"), spicy(2))),
        ("meetha kya hai", "hinglish", sweet),
        ("murgh makhani", "hinglish", name("butter chicken", "murgh makhani")),
        ("bina mirch ka paneer", "hinglish", both(name("paneer"), mild)),
        ("chawal", "hinglish", name("rice", "chawal", "biryani", "pulao", "kheer")),
        ("panir tika", "hinglish", name("paneer tikka")),
        ("biriyani veg", "hinglish", name("vegetable biryani")),
    ],
) + _cases(
    "test",
    [
        ("garlic naan", "en", name("garlic naan")),
        ("butter chiken", "en", name("butter chicken")),
        ("okra", "en", name("bhindi")),
        ("chickpeas", "en", name("chana", "missi", "onion bhaji", "papdi")),
        ("spinach", "en", name("palak", "hara bhara")),
        ("seafood", "en", fish),
        ("something for dessert", "en", sweet),
        ("tea", "en", name("chai")),
        ("yoghurt side dish", "en", name("raita")),
        ("minced meat on a skewer", "en", name("seekh")),
        ("fried snack with potato", "en", both(name("samosa", "tikki", "aloo"), meatless)),
        ("very hot mutton", "en", both(name("mutton", "seekh", "keema"), spicy(3))),
        ("plain rice", "en", name("steamed rice")),
        ("बैंगन", "hi", name("baingan")),
        ("दाल मखनी", "hi", name("dal makhani")),
        ("चाय", "hi", name("chai")),
        ("लहसुन वाली नान", "hi", name("garlic naan")),
        ("अंडे की सब्ज़ी", "hi", name("egg", "anda")),
        ("दही वाला कुछ", "hi", name("raita", "chaat", "lassi", "korma")),
        ("नींबू पानी जैसा कुछ", "hi", name("lime soda")),
        ("मटन", "hi", name("mutton", "seekh")),
        ("बिना प्याज़ का चावल", "hi", name("steamed rice", "jeera rice")),
        ("anda curry", "hinglish", name("egg curry")),
        ("kuch thanda peene ko", "hinglish", drink),
        ("chatpata chaat", "hinglish", name("chaat")),
        ("gosht", "hinglish", name("mutton", "seekh", "keema")),
        ("bhindi ki sabzi", "hinglish", name("bhindi")),
        ("teekha chicken tikka", "hinglish", both(chicken, spicy(2))),
        ("garam meethi cheez", "hinglish", sweet),
        ("palak panir", "hinglish", name("palak paneer")),
    ],
)
