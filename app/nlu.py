"""Turning a patient's message into something the bot can act on.

This is deliberately simple rule-based matching, not a language model: it is
fast, free, works offline, and every decision can be read and corrected by
hand. It handles Egyptian Arabic and English, because that is how patients
actually write.

What it can pull out of a message:
  - the intent (book / reschedule / cancel / confirm / deny / greeting)
  - a day (weekday name, "tomorrow", "today", "the day after tomorrow")
  - a time ("10:30", "الساعة 3 العصر", "5pm")
  - a number, for picking one of the offered slots
"""

import re
from datetime import timedelta

ARABIC_INDIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# after normalisation: alef forms merged, ى -> ي, ة -> ه, no tashkeel, lowercase
_WORD_RE = re.compile(r"[0-9a-z\u0621-\u064A:]+")

BOOK = {"حجز", "احجز", "احجزلي", "احجزه", "ميعاد", "موعد", "مواعيد", "عايز", "عاوزه",
        "عاوز", "ابغي", "book", "booking", "appointment", "reserve", "schedule"}
RESCHEDULE = {"تاجيل", "اجل", "اجله", "اجلها", "ناجل", "اجلو", "reschedule", "postpone"}
CANCEL = {"الغاء", "الغي", "الغيه", "الغيها", "نلغي", "كنسل", "الكنسل", "cancel"}
CONFIRM = {"تمام", "تمم", "ايوه", "ايوا", "ماشي", "موافق", "موافقه", "اكيد", "اكيده",
           "صح", "يلا", "اه", "ok", "okay", "yes", "yep", "confirm", "confirmed", "sure"}
DENY = {"لا", "لاء", "مش", "no", "nope", "رفض"}
GREETING = {"سلام", "سلامو", "السلام", "عليكم", "اهلا", "هاي", "hi", "hello", "hey",
            "مرحبا", "ازيك", "صباح", "مساء"}
HELP = {"مساعده", "help", "تعليمات", "helpme"}
THANKS = {"شكرا", "متشكره", "متشكر", "thanks", "thank", "thx"}

RESCHEDULE_PHRASES = ["غير الميعاد", "ميعاد تاني", "وقت تاني", "يوم تاني", "another time"]

WEEKDAYS = {"الاحد": 6, "الحد": 6, "الاثنين": 0, "الاتنين": 0, "الاثنين": 0,
            "الثلاثاء": 1, "التلات": 1, "الاربعاء": 2, "الاربع": 2,
            "الخميس": 3, "الجمعه": 4, "السبت": 5}

RELATIVE_DAYS = {"النهارده": 0, "today": 0, "بكره": 1, "غدا": 1, "tomorrow": 1}

ORDINALS = {"الاول": 1, "الاولي": 1, "التاني": 2, "التانيه": 2, "التالت": 3,
            "التالته": 3, "الرابع": 4, "الخامس": 5, "السادس": 6}

AM_WORDS = {"ص", "صباحا", "صباح", "الصبح", "am", "morning"}
PM_WORDS = {"م", "مساء", "مساءا", "العصر", "الظهر", "بعد", "pm", "بالليل", "الليل", "evening"}


def normalize(text):
    """Make Arabic and English text comparable."""
    if not text:
        return ""
    text = text.translate(ARABIC_INDIC_DIGITS)
    text = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", text)  # tashkeel and tatweel
    for source, target in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(source, target)
    text = text.lower()
    text = re.sub(r"[^0-9a-z\u0621-\u064A:\s]", " ", text)
    # "أأجل" becomes "ااجل" after merging the alefs; collapse it back to "اجل"
    text = re.sub(r"ا{2,}", "ا", text)
    return " ".join(text.split())


def words(text):
    return _WORD_RE.findall(normalize(text))


def detect_intents(text):
    """Every intent the message seems to carry. The caller picks by context."""
    tokens = set(words(text))
    flat = normalize(text)
    intents = set()
    if tokens & CANCEL:
        intents.add("cancel")
    if tokens & RESCHEDULE or any(phrase in flat for phrase in RESCHEDULE_PHRASES):
        intents.add("reschedule")
    if tokens & BOOK:
        intents.add("book")
    if tokens & CONFIRM:
        intents.add("confirm")
    if tokens & DENY:
        intents.add("deny")
    if tokens & GREETING:
        intents.add("greeting")
    if tokens & HELP:
        intents.add("help")
    if tokens & THANKS:
        intents.add("thanks")
    return intents


def detect_date(text, today):
    """Return a date, or None if the message does not name a day."""
    flat = normalize(text)
    if "بعد بكره" in flat or "بعد غدا" in flat:
        return today + timedelta(days=2)
    tokens = words(text)
    for token in tokens:
        if token in RELATIVE_DAYS:
            return today + timedelta(days=RELATIVE_DAYS[token])
    for token in tokens:
        if token in WEEKDAYS:
            target = WEEKDAYS[token]
            delta = (target - today.weekday()) % 7
            return today + timedelta(days=delta)
    return None


def detect_time(text):
    """Return (hour, minute) in 24h form, or None."""
    flat = normalize(text)
    tokens = set(words(text))
    is_pm = bool(tokens & PM_WORDS)
    is_am = bool(tokens & AM_WORDS) and not is_pm

    match = re.search(r"(\d{1,2})\s*(?:am|pm)", flat)      # "5pm", "5 pm"
    if match:
        hour, minute = int(match.group(1)), 0
    elif re.search(r"\b(\d{1,2}):(\d{2})\b", flat):
        match = re.search(r"\b(\d{1,2}):(\d{2})\b", flat)
        hour, minute = int(match.group(1)), int(match.group(2))
    else:
        match = re.search(r"(\d{1,2})", flat)
        if not match:
            return None
        # a bare number only means a time if the message says so
        if not ({"الساعه", "ساعه", "at"} & tokens or is_pm or is_am):
            return None
        hour, minute = int(match.group(1)), 0

    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    if is_pm and hour < 12:
        hour += 12
    elif is_am and hour == 12:
        hour = 0
    elif not is_pm and not is_am and hour <= 7:
        hour += 12  # a clinic patient saying "3" means 3 in the afternoon
    return hour, minute


def detect_choice(text, count):
    """Return a 1-based index into the offered slots, or None."""
    flat = normalize(text)
    if re.fullmatch(r"\d{1,2}", flat):
        value = int(flat)
    else:
        match = re.search(r"(?:رقم|number)\s*(\d{1,2})", flat)
        if match:
            value = int(match.group(1))
        else:
            value = next((ORDINALS[t] for t in words(text) if t in ORDINALS), None)
    if value is None:
        return None
    if 1 <= value <= count:
        return value
    return None


def looks_arabic(text):
    return bool(re.search(r"[\u0600-\u06FF]", text or ""))
