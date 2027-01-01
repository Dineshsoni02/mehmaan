"""What the assistant says when code, not the model, decides the words."""

from __future__ import annotations

from typing import Literal

Lang = Literal["en", "hi", "hinglish"]

LINES: dict[str, dict[Lang, str]] = {
    "person": {
        "en": "I have told the staff. Someone will come to your table.",
        "hi": "मैंने स्टाफ़ को बता दिया है। कोई आपकी टेबल पर आएगा।",
        "hinglish": "Maine staff ko bata diya hai. Koi aapki table par aayega.",
    },
    "asked_staff": {
        "en": "I have asked the staff to decide. You will see their answer here.",
        "hi": "मैंने स्टाफ़ से पूछा है। उनका जवाब आपको यहीं दिखेगा।",
        "hinglish": "Maine staff se poochha hai. Unka jawab aapko yahin dikhega.",
    },
    "off_topic": {
        "en": "I can only help with the food, your order and your table. What would you like?",
        "hi": "मैं यहाँ सिर्फ़ खाने, ऑर्डर और टेबल में मदद कर सकता हूँ। आप क्या लेंगे?",
        "hinglish": "Main sirf khane, order aur table mein madad kar sakta hoon. Aap kya lenge?",
    },
    "confused": {
        "en": "Sorry, I did not get that. Try other words, use the menu, or ask the staff.",
        "hi": "माफ़ कीजिए, मैं समझ नहीं पाया। दूसरे शब्दों में लिखें, मेन्यू देखें या स्टाफ़ से पूछें।",
        "hinglish": "Maaf kijiye, samajh nahi aaya. Dusre shabdon mein likhiye, menu dekhiye ya "
        "staff se poochhiye.",
    },
    "price_on_card": {
        "en": "You will find the exact price in the menu and in your cart.",
        "hi": "सही दाम मेन्यू और आपके कार्ट में दिखते हैं।",
        "hinglish": "Sahi daam menu aur aapke cart mein dikhte hain.",
    },
    "cart": {
        "en": "Your cart comes to {total} with tax. Check it and tap to send.",
        "hi": "आपका कार्ट टैक्स के साथ {total} का है। देखकर भेजने के लिए टैप करें।",
        "hinglish": "Aapka cart tax ke saath {total} ka hai. Dekh kar bhejne ke liye tap kijiye.",
    },
    "cart_empty": {
        "en": "Your cart is empty now.",
        "hi": "आपका कार्ट अब ख़ाली है।",
        "hinglish": "Aapka cart ab khaali hai.",
    },
    # Allergens. Every answer is put together here from the restaurant's own data.
    "allergen_yes": {
        "en": "{dish}: the restaurant lists {found}.",
        "hi": "{dish}: रेस्टोरेंट के अनुसार इसमें {found} है।",
        "hinglish": "{dish}: restaurant ke hisaab se ismein {found} hai.",
    },
    "allergen_none": {
        "en": "{dish}: the restaurant lists none of these: {all}.",
        "hi": "{dish}: रेस्टोरेंट ने इनमें से कुछ नहीं बताया है: {all}।",
        "hinglish": "{dish}: restaurant ne inmein se kuch nahi bataya hai: {all}.",
    },
    "allergen_unknown": {
        "en": "{dish}: I do not know. The restaurant has not told me what is in it.",
        "hi": "{dish}: मुझे नहीं पता। रेस्टोरेंट ने नहीं बताया कि इसमें क्या है।",
        "hinglish": "{dish}: mujhe nahi pata. Restaurant ne nahi bataya ki ismein kya hai.",
    },
    "allergen_which": {
        "en": "I do not know that. Tell me the name of the dish and I will look up what the "
        "restaurant has listed.",
        "hi": "यह मुझे नहीं पता। डिश का नाम बताइए, मैं देखूँगा कि रेस्टोरेंट ने क्या बताया है।",
        "hinglish": "Yeh mujhe nahi pata. Dish ka naam bataiye, main dekhunga ki restaurant ne "
        "kya bataya hai.",
    },
    "allergen_ask_staff": {
        "en": "Please confirm with the staff before you order.",
        "hi": "ऑर्डर करने से पहले कृपया स्टाफ़ से पक्का कर लें।",
        "hinglish": "Order karne se pehle please staff se confirm kar lijiye.",
    },
}

ALLERGEN_NAMES: dict[str, dict[Lang, str]] = {
    "milk": {"en": "milk", "hi": "दूध", "hinglish": "doodh (milk)"},
    "gluten": {"en": "gluten", "hi": "ग्लूटेन", "hinglish": "gluten"},
    "nuts": {"en": "nuts", "hi": "मेवे", "hinglish": "nuts"},
    "peanut": {"en": "peanut", "hi": "मूँगफली", "hinglish": "moongphali (peanut)"},
    "sesame": {"en": "sesame", "hi": "तिल", "hinglish": "til (sesame)"},
    "soy": {"en": "soy", "hi": "सोया", "hinglish": "soya"},
    "egg": {"en": "egg", "hi": "अंडा", "hinglish": "anda (egg)"},
    "mustard": {"en": "mustard", "hi": "सरसों", "hinglish": "sarson (mustard)"},
    "fish": {"en": "fish", "hi": "मछली", "hinglish": "machhli (fish)"},
    "shellfish": {"en": "shellfish", "hi": "झींगा जैसे सीफ़ूड", "hinglish": "shellfish"},
}


def line(name: str, lang: Lang, **values: str) -> str:
    return LINES[name][lang].format(**values)


def rupees(paise: int) -> str:
    """₹1,23,456 or ₹78.50, grouped the Indian way. The same as `money.ts`."""
    whole, rest = divmod(paise, 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail]) + (f".{rest:02d}" if rest else "")
