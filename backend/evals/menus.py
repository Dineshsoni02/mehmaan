"""The demo menu, and the same menu grown to 400 dishes with made-up neighbours."""

from __future__ import annotations

from itertools import product

from app.seed_data import MENU, Category, Item

# English, Hindi, romanised, diet
MAINS = (
    ("Paneer", "पनीर", "paneer", "veg"),
    ("Mushroom", "मशरूम", "mushroom khumb", "vegan"),
    ("Aloo", "आलू", "aloo", "vegan"),
    ("Gobi", "गोभी", "gobi gobhi", "vegan"),
    ("Soya chaap", "सोया चाप", "soya chaap", "vegan"),
    ("Kala chana", "काला चना", "kala chana", "vegan"),
    ("Rajma", "राजमा", "rajma", "vegan"),
    ("Kathal", "कटहल", "kathal", "vegan"),
    ("Baby corn", "बेबी कॉर्न", "baby corn", "vegan"),
    ("Egg", "अंडा", "anda egg", "egg"),
    ("Chicken", "चिकन", "chicken murgh", "non_veg"),
    ("Mutton", "मटन", "mutton gosht", "non_veg"),
    ("Keema", "कीमा", "keema", "non_veg"),
    ("Fish", "मछली", "machhli fish", "non_veg"),
    ("Prawn", "झींगा", "jhinga prawn", "non_veg"),
)
# English, Hindi, romanised, spice, description
STYLES = (
    ("{} korma", "{} कोरमा", "{} korma", 1, "In a mild almond and yoghurt gravy"),
    ("{} do pyaza", "{} दो प्याज़ा", "{} do pyaza", 2, "With onions, twice over"),
    ("{} handi", "{} हांडी", "{} handi", 2, "Slow-cooked in a clay pot"),
    ("{} kolhapuri", "{} कोल्हापुरी", "{} kolhapuri", 3, "Fiery red chilli and coconut"),
    ("{} vindaloo", "{} विंदालू", "{} vindaloo", 3, "Vinegar, garlic and a lot of chilli"),
    ("{} malai", "{} मलाई", "{} malai", 0, "Cream, white pepper, cardamom"),
    ("{} methi", "{} मेथी", "{} methi", 1, "With fenugreek leaves"),
    ("{} pepper fry", "{} पेपर फ्राई", "{} kali mirch fry", 3, "Black pepper and curry leaves"),
    ("{} pakora", "{} पकौड़ा", "{} pakora pakoda", 1, "Fried in gram flour batter"),
    ("{} 65", "{} 65", "{} 65", 3, "Crisp, red, with curry leaves"),
    ("{} roll", "{} रोल", "{} roll kathi", 2, "Wrapped in a paratha with onion"),
    ("{} pulao", "{} पुलाव", "{} pulao", 1, "Cooked with basmati and whole spices"),
    ("{} paratha", "{} पराठा", "{} paratha", 1, "Stuffed whole wheat bread"),
    ("{} soup", "{} सूप", "{} soup shorba", 0, "Light broth with coriander"),
    ("{} salad", "{} सलाद", "{} salad", 0, "Cold, with lime and herbs"),
    ("Afghani {}", "अफ़ग़ानी {}", "afghani {}", 0, "Cream and cheese marinade, grilled"),
    ("Achari {}", "अचारी {}", "achari {}", 2, "Pickle spices"),
    ("Hariyali {}", "हरियाली {}", "hariyali {}", 1, "Mint and coriander marinade"),
    ("Lahori {}", "लाहौरी {}", "lahori {}", 3, "Dark gravy, Lahore style"),
    ("Coconut {}", "नारियल {}", "nariyal {}", 1, "Coconut milk and curry leaves"),
    ("Chettinad {}", "चेट्टिनाड {}", "chettinad {}", 3, "Roasted spices, southern style"),
    ("{} momos", "{} मोमो", "{} momo momos", 1, "Steamed dumplings, red chutney"),
    ("{} cutlet", "{} कटलेट", "{} cutlet", 1, "Crumbed and fried"),
    ("{} bhurji", "{} भुर्जी", "{} bhurji", 2, "Scrambled with onion and tomato"),
)


def grown(size: int) -> tuple[Category, ...]:
    """`size` dishes: the real demo menu and as many neighbours as it takes."""
    have = sum(len(c.items) for c in MENU)
    extra = []
    for n, (style, main) in enumerate(product(STYLES, MAINS)):
        if have + n >= size:
            break
        en, hi, roman, diet = main
        name = style[0].format(en if style[0].startswith("{}") else en.lower())
        extra.append(
            Item(
                name,
                style[1].format(hi),
                style[2].format(roman),
                12000 + 500 * ((n * 7) % 60),
                diet,
                style[3],
                None,
                "",
                style[4],
                "",
            )
        )
    return (*MENU, Category("House specials", "ख़ास पकवान", tuple(extra))) if extra else MENU
