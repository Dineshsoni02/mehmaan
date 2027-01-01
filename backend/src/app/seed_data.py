"""One made-up restaurant. Prices, names and allergens are invented for the demo.

`allergens=None` is deliberate on some dishes: the restaurant "has not told us",
and the app must say so instead of guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ALLERGENS = (
    "milk",
    "gluten",
    "nuts",
    "peanut",
    "sesame",
    "soy",
    "egg",
    "mustard",
    "fish",
    "shellfish",
)

RESTAURANT_EN = "Imli Lantern"
RESTAURANT_HI = "इमली लालटेन"


@dataclass(frozen=True)
class Opt:
    en: str
    hi: str
    delta: int = 0


@dataclass(frozen=True)
class Group:
    en: str
    hi: str
    options: tuple[Opt, ...]
    min_select: int = 0
    max_select: int = 1


@dataclass(frozen=True)
class Item:
    en: str
    hi: str
    roman: str
    price: int
    diet: str
    spice: int
    allergens: tuple[str, ...] | None
    art: str
    desc_en: str
    desc_hi: str
    groups: tuple[Group, ...] = ()
    stock_count: int | None = None


@dataclass(frozen=True)
class Category:
    en: str
    hi: str
    items: tuple[Item, ...] = field(default_factory=tuple)


def _portion(extra: int) -> Group:
    return Group("Portion", "मात्रा", (Opt("Half", "हाफ"), Opt("Full", "फुल", extra)), min_select=1)


_BUTTER = Group("Extras", "अतिरिक्त", (Opt("Extra butter", "ज़्यादा मक्खन", 2000),))
_HEAT = Group(
    "Spice level",
    "तीखापन",
    (Opt("Mild", "कम"), Opt("Medium", "मध्यम"), Opt("Hot", "तेज़")),
    min_select=1,
)

MENU: tuple[Category, ...] = (
    Category(
        "Small plates",
        "शुरुआत",
        (
            Item(
                "Samosa (2 pieces)", "समोसा (2 पीस)", "samosa", 6000, "veg", 1,
                ("gluten",), "fried:#c98a3a:#6f9b3c",
                "Crisp pastry, potato and pea filling, tamarind chutney",
                "खस्ता समोसा, आलू-मटर भरावन, इमली की चटनी",
            ),
            Item(
                "Aloo tikki chaat", "आलू टिक्की चाट", "aloo tikki chaat", 9000, "veg", 2,
                ("milk",), "chaat:#b9742f:#f4ead4",
                "Griddled potato cakes under yoghurt and two chutneys",
                "तवे की आलू टिक्की, दही और दो चटनियाँ",
            ),
            Item(
                "Papdi chaat", "पापड़ी चाट", "papdi chaat papri", 9500, "veg", 1,
                ("milk", "gluten"), "chaat:#d8a24a:#fbf3e2",
                "Crackers, chickpeas, yoghurt, pomegranate",
                "पापड़ी, छोले, दही और अनार",
            ),
            Item(
                "Onion bhaji", "प्याज़ भजिया", "pyaz bhajiya pakora", 8000, "vegan", 1,
                None, "fried:#b8651b:#7fa650",
                "Onion fritters in chickpea batter",
                "बेसन में लिपटे प्याज़ के पकोड़े",
            ),
            Item(
                "Hara bhara kebab", "हरा भरा कबाब", "hara bhara kabab", 16000, "veg", 1,
                ("gluten", "milk"), "fried:#4f7a34:#a9c66c",
                "Spinach, pea and paneer patties",
                "पालक, मटर और पनीर की टिक्की",
            ),
            Item(
                "Chilli paneer", "चिली पनीर", "chilli paneer spicy", 24000, "veg", 3,
                ("milk", "soy", "gluten"), "curry:#8e2f17:#f6e7c8",
                "Paneer tossed with green chilli, soy and peppers",
                "हरी मिर्च, सोया सॉस और शिमला मिर्च में पनीर",
                (_portion(9000),),
            ),
        ),
    ),
    Category(
        "From the tandoor",
        "तंदूर से",
        (
            Item(
                "Paneer tikka", "पनीर टिक्का", "paneer tikka", 26000, "veg", 2,
                ("milk", "mustard"), "skewer:#d9731f:#4f8a3c",
                "Charred paneer in mustard and yoghurt marinade",
                "सरसों और दही में मैरीनेट किया भुना पनीर",
                (_HEAT,),
            ),
            Item(
                "Tandoori broccoli", "तंदूरी ब्रोकली", "tandoori broccoli", 24000, "veg", 1,
                ("milk", "nuts"), "skewer:#5d8a35:#f0dfb4",
                "Broccoli in cashew and cardamom cream",
                "काजू और इलायची की क्रीम में ब्रोकली",
            ),
            Item(
                "Chicken tikka", "चिकन टिक्का", "murgh chicken tikka", 32000, "non_veg", 2,
                ("milk", "mustard"), "skewer:#c9481c:#e9c25a",
                "Boneless chicken, Kashmiri chilli, lime",
                "बोनलेस चिकन, कश्मीरी मिर्च और नींबू",
                (_HEAT,),
            ),
            Item(
                "Tandoori chicken", "तंदूरी चिकन", "tandoori murgh chicken", 29000, "non_veg", 2,
                ("milk",), "skewer:#b5321b:#7ea84a",
                "On the bone, marinated overnight",
                "रात भर मैरीनेट किया हुआ, हड्डी वाला",
                (_portion(23000),),
            ),
            Item(
                "Ajwain fish tikka", "अजवाइन फिश टिक्का", "ajwain fish machli tikka", 36000,
                "non_veg", 2, ("fish", "milk"), "skewer:#dfa032:#5d8a35",
                "River fish with carom seed",
                "अजवाइन के साथ मछली",
                stock_count=8,
            ),
            Item(
                "Seekh kebab", "सीख कबाब", "seekh kabab mutton", 34000, "non_veg", 3,
                None, "skewer:#7a3b1e:#c94f2c",
                "Minced mutton, green chilli, coriander",
                "मटन कीमा, हरी मिर्च और धनिया",
            ),
        ),
    ),
    Category(
        "Curries",
        "सब्ज़ी और करी",
        (
            Item(
                "Dal makhani", "दाल मखनी", "dal makhani daal makhni", 24000, "veg", 1,
                ("milk",), "curry:#5b2c1a:#f3e0c0",
                "Black lentils simmered overnight with butter",
                "रात भर पकी काली दाल, मक्खन के साथ",
            ),
            Item(
                "Dal tadka", "दाल तड़का", "dal tadka yellow daal", 19000, "vegan", 1,
                ("mustard",), "curry:#e0a021:#a8321c",
                "Yellow lentils, cumin and garlic tempering",
                "पीली दाल, जीरा-लहसुन का तड़का",
            ),
            Item(
                "Paneer butter masala", "पनीर बटर मसाला", "paneer makhani butter masala", 29000,
                "veg", 1, ("milk", "nuts"), "curry:#d4551d:#f8ead0",
                "Paneer in tomato, cashew and butter",
                "टमाटर, काजू और मक्खन की ग्रेवी में पनीर",
            ),
            Item(
                "Kadhai paneer", "कड़ाही पनीर", "kadai karahi paneer spicy", 28000, "veg", 3,
                ("milk",), "curry:#a63a17:#4f8a3c",
                "Paneer, peppers, crushed coriander and chilli",
                "पनीर, शिमला मिर्च, कुटा धनिया और मिर्च",
            ),
            Item(
                "Palak paneer", "पालक पनीर", "palak paneer saag", 27000, "veg", 1,
                ("milk",), "curry:#3f6b2a:#f7efd8",
                "Paneer in spinach and garlic",
                "पालक और लहसुन में पनीर",
            ),
            Item(
                "Chana masala", "चना मसाला", "chole chana masala", 21000, "vegan", 2,
                None, "curry:#9a5a22:#d9b46a",
                "Chickpeas with dried mango and ginger",
                "अमचूर और अदरक वाले छोले",
            ),
            Item(
                "Baingan bharta", "बैंगन भरता", "baingan bharta", 22000, "vegan", 2,
                (), "curry:#6d4327:#6fa043",
                "Fire-roasted aubergine, tomato, green chilli",
                "आग पर भुना बैंगन, टमाटर और हरी मिर्च",
            ),
            Item(
                "Bhindi masala", "भिंडी मसाला", "bhindi masala okra", 21000, "vegan", 2,
                (), "curry:#587a2c:#c5702a",
                "Okra with onion and dry spices",
                "प्याज़ और सूखे मसालों में भिंडी",
            ),
            Item(
                "Butter chicken", "बटर चिकन", "murgh makhani butter chicken", 34000, "non_veg", 1,
                ("milk", "nuts"), "curry:#dd6a20:#fbeed6",
                "Tandoori chicken in tomato and butter",
                "टमाटर-मक्खन की ग्रेवी में तंदूरी चिकन",
                (_portion(20000),),
            ),
            Item(
                "Chicken curry", "चिकन करी", "desi chicken curry murgh", 31000, "non_veg", 2,
                (), "curry:#8f3d18:#5e8f36",
                "Home-style, onion and whole spices",
                "घर जैसा, प्याज़ और खड़े मसाले",
            ),
            Item(
                "Egg curry", "अंडा करी", "anda egg curry", 22000, "egg", 2,
                ("egg",), "curry:#b04a1a:#fff3d2",
                "Boiled eggs in onion and tomato gravy",
                "प्याज़-टमाटर की ग्रेवी में उबले अंडे",
            ),
            Item(
                "Mutton rogan josh", "मटन रोगन जोश", "mutton rogan josh gosht", 42000, "non_veg", 3,
                ("milk",), "curry:#7c1f12:#d98a3c",
                "Slow-cooked mutton, Kashmiri chilli, fennel",
                "धीमी आँच पर पका मटन, कश्मीरी मिर्च और सौंफ",
                stock_count=12,
            ),
        ),
    ),
    Category(
        "Breads",
        "रोटी और नान",
        (
            Item(
                "Tandoori roti", "तंदूरी रोटी", "tandoori roti", 2500, "vegan", 0,
                ("gluten",), "bread:#c9975a:#7a4a22", "Whole wheat", "गेहूँ की रोटी",
            ),
            Item(
                "Butter naan", "बटर नान", "butter naan", 5500, "veg", 0,
                ("gluten", "milk"), "bread:#e9c58a:#a9672b",
                "Soft, blistered, brushed with butter", "नरम नान, ऊपर से मक्खन",
                (_BUTTER,),
            ),
            Item(
                "Garlic naan", "लहसुन नान", "garlic lehsun naan", 7000, "veg", 0,
                ("gluten", "milk"), "bread:#e6bd78:#5d8a35",
                "With garlic and coriander", "लहसुन और धनिया के साथ",
                (_BUTTER,),
            ),
            Item(
                "Laccha paratha", "लच्छा पराठा", "laccha lachha paratha", 6000, "veg", 0,
                ("gluten", "milk"), "bread:#d8a55c:#8d5526",
                "Layered whole wheat", "परतदार पराठा",
            ),
            Item(
                "Missi roti", "मिस्सी रोटी", "missi roti besan", 5000, "vegan", 1,
                None, "bread:#d9a03a:#7b8f33",
                "Chickpea flour, onion, ajwain", "बेसन, प्याज़ और अजवाइन",
            ),
        ),
    ),
    Category(
        "Rice",
        "चावल",
        (
            Item(
                "Steamed rice", "सादा चावल", "sada chawal plain rice", 12000, "vegan", 0,
                (), "rice:#f6efdd:#d9cba6", "Aged basmati", "पुराना बासमती",
            ),
            Item(
                "Jeera rice", "जीरा राइस", "jeera rice chawal", 15000, "veg", 0,
                ("milk",), "rice:#f1e2b8:#7a5526", "Basmati, cumin, ghee", "बासमती, जीरा और घी",
            ),
            Item(
                "Vegetable biryani", "वेज बिरयानी", "veg biryani biriyani", 26000, "veg", 2,
                ("milk", "nuts"), "rice:#e3a53a:#4f8a3c",
                "Layered with vegetables, sealed and steamed",
                "सब्ज़ियों की परतें, दम पर पकी",
            ),
            Item(
                "Chicken biryani", "चिकन बिरयानी", "chicken biryani murgh biriyani", 32000,
                "non_veg", 2, ("milk",), "rice:#d98a2b:#a8321c",
                "On the bone, saffron, fried onion",
                "हड्डी वाला चिकन, केसर और भुना प्याज़",
                stock_count=15,
            ),
        ),
    ),
    Category(
        "On the side",
        "साथ में",
        (
            Item(
                "Boondi raita", "बूंदी रायता", "boondi raita dahi", 9000, "veg", 0,
                ("milk",), "bowl:#f7f0df:#d9a03a",
                "Yoghurt, gram pearls, roasted cumin", "दही, बूंदी और भुना जीरा",
            ),
            Item(
                "Kachumber salad", "कचूमर सलाद", "kachumber salad", 8000, "vegan", 0,
                (), "bowl:#6fa043:#c9402a",
                "Cucumber, tomato, onion, lime", "खीरा, टमाटर, प्याज़ और नींबू",
            ),
            Item(
                "Masala papad", "मसाला पापड़", "masala papad", 5000, "vegan", 1,
                None, "bread:#dcae5e:#b5321b",
                "Roasted papad, onion, tomato, chilli", "भुना पापड़, प्याज़, टमाटर और मिर्च",
            ),
        ),
    ),
    Category(
        "Sweets and drinks",
        "मीठा और पेय",
        (
            Item(
                "Gulab jamun (2 pieces)", "गुलाब जामुन (2 पीस)", "gulab jamun meetha", 9000,
                "veg", 0, ("milk", "gluten"), "sweet:#7a3514:#e9b04a",
                "Warm, in cardamom syrup", "गरम, इलायची की चाशनी में",
            ),
            Item(
                "Rice kheer", "चावल की खीर", "chawal kheer meetha", 10000, "veg", 0,
                ("milk", "nuts"), "bowl:#f5e6c6:#b8762e",
                "Slow-cooked milk, rice, almond", "धीमी आँच का दूध, चावल और बादाम",
            ),
            Item(
                "Kulfi", "कुल्फ़ी", "kulfi ice cream meetha", 9000, "veg", 0,
                None, "sweet:#e8d3a0:#7fa650",
                "Pistachio, frozen in a clay cup", "पिस्ता कुल्फ़ी, मिट्टी के कप में",
                stock_count=6,
            ),
            Item(
                "Sweet lassi", "मीठी लस्सी", "meethi lassi", 8000, "veg", 0,
                ("milk",), "glass:#fbf3df:#e0a021",
                "Churned yoghurt, a pinch of cardamom", "मथा हुआ दही, चुटकी भर इलायची",
            ),
            Item(
                "Masala chai", "मसाला चाय", "masala chai tea", 4000, "veg", 0,
                ("milk",), "glass:#b9763a:#6d3c1a",
                "Ginger, cardamom, strong", "अदरक और इलायची वाली कड़क चाय",
            ),
            Item(
                "Fresh lime soda", "नींबू सोडा", "nimbu soda lime", 7000, "vegan", 0,
                (), "glass:#dfe8a8:#7fa650",
                "Sweet, salted or both", "मीठा, नमकीन या मिला-जुला",
                (
                    Group(
                        "Taste",
                        "स्वाद",
                        (Opt("Sweet", "मीठा"), Opt("Salted", "नमकीन"), Opt("Mixed", "मिला-जुला")),
                        min_select=1,
                    ),
                ),
            ),
        ),
    ),
)  # fmt: skip

TABLES: tuple[str, ...] = tuple(str(n) for n in range(1, 13))


@dataclass(frozen=True)
class Notice:
    en: str
    hi: str
    body_en: str
    body_hi: str


# What the assistant may say about the place. Invented, like the restaurant.
POLICIES: tuple[Notice, ...] = (
    Notice(
        "Opening hours", "खुलने का समय",
        "Open every day from noon to 11 pm. The kitchen takes the last order at 10:30 pm.",
        "हर दिन दोपहर 12 से रात 11 बजे तक। रसोई आख़िरी ऑर्डर रात 10:30 बजे लेती है।",
    ),
    Notice(
        "Parking", "पार्किंग",
        "There is free parking behind the building for cars and two-wheelers.",
        "इमारत के पीछे कार और दोपहिया के लिए मुफ़्त पार्किंग है।",
    ),
    Notice(
        "Allergies", "एलर्जी",
        "All food is made in one kitchen that uses milk, wheat, nuts, sesame, egg and fish. "
        "Tell the staff about an allergy before you order.",
        "सारा खाना एक ही रसोई में बनता है जहाँ दूध, गेहूँ, मेवे, तिल, अंडा और मछली इस्तेमाल होते हैं। "
        "एलर्जी हो तो ऑर्डर से पहले स्टाफ़ को बताएँ।",
    ),
    Notice(
        "Paying", "भुगतान",
        "Pay at the counter or at the table when you leave: cash, card or UPI.",
        "जाते समय काउंटर पर या टेबल पर भुगतान करें: नकद, कार्ड या UPI।",
    ),
    Notice(
        "Children", "बच्चे",
        "High chairs are available. Ask the staff for less spice in any curry.",
        "बच्चों की ऊँची कुर्सियाँ मिलती हैं। किसी भी सब्ज़ी में कम मिर्च के लिए स्टाफ़ से कहें।",
    ),
    Notice(
        "Wi-Fi", "वाई-फ़ाई",
        "The guest Wi-Fi password is on the card on your table.",
        "मेहमानों के वाई-फ़ाई का पासवर्ड आपकी टेबल के कार्ड पर है।",
    ),
)  # fmt: skip
