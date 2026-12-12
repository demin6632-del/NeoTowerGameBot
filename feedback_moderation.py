"""Conservative text screening for player feedback and the NEXUS alpha group.

Ambiguous or merely topical mentions are intentionally not punished automatically.
"""
import re
import unicodedata


_POLITICAL_TERMS = (
    r"(?:полит\w*|выбор\w*|избирательн\w*|президент\w*|депутат\w*|парти\w*|"
    r"правительств\w*|государственн\w* дум\w*|кандидат\w*|"
    r"путин\w*|трамп\w*|байден\w*|макрон\w*|зеленск\w*)"
)

# A political term alone is NOT a violation. Require an invitation to debate,
# campaigning/endorsement, or an explicit political stance.
_POLITICAL_PATTERNS = (
    re.compile(
        r"(?<!\w)(?:давайте\s+обсудим|обсудим|поговорим\s+о|"
        r"что\s+думаете\s+о|ваше\s+мнение\s+о|"
        r"кто\s+за|кто\s+против)\b.{0,100}(?<!\w)" + _POLITICAL_TERMS + r"(?!\w)",
        re.I,
    ),
    re.compile(
        r"(?<!\w)(?:голосуй\w*\s+за|поддерж\w*\s+"
        r"(?:кандидат\w*|парти\w*|президент\w*)|"
        r"выбирайте\s+(?:кандидат\w*|парти\w*))\b",
        re.I,
    ),
    re.compile(
        r"(?<!\w)(?:я\s+(?:за|против)|мы\s+(?:за|против))\s+"
        + _POLITICAL_TERMS + r"(?!\w)",
        re.I,
    ),
)

_RULES = (
    ("Политические обсуждения в сообществе запрещены", _POLITICAL_PATTERNS),
    ("Религиозные споры в сообществе запрещены", re.compile(
        r"(?<!\w)(?:религи\w*|религ\w*|церкв\w*|ислам\w*|мусульман\w*|"
        r"христиан\w*|православ\w*|католик\w*|атеист\w*|буддизм\w*|"
        r"иудаизм\w*|синагог\w*|мечет\w*)(?!\w)", re.I)),
    ("Угрозы и призывы к насилию запрещены", re.compile(
        r"(?:убью|убить|убей|пристрелю|взорву|сожгу|найду и расправ|"
        r"угрожаю|угроза расправ|желаю смерти|смерть всем)", re.I)),
    ("Оскорбления и травля запрещены", re.compile(
        r"(?<!\w)(?:идиот\w*|дебил\w*|мраз\w*|урод\w*|"
        r"тупиц\w*|ничтожество|сука|бляд\w*|блять\w*|бля\w*|"
        r"хуй\w*|хуятин\w*|хуйн\w*|хует\w*|хуев\w*|хуёв\w*|хуесос\w*|"
        r"нахуй\w*|пизд\w*|пидор\w*|пидар\w*)(?!\w)", re.I)),
    ("Разжигание ненависти запрещено", re.compile(
        r"(?:уничтожить всех|убивать всех|нелюди|рас\w* высш\w*|"
        r"ненавижу всех [а-яё]+)", re.I)),
)


def inspect_feedback_text(value):
    """Return a clear reason for obvious rule violations, otherwise None."""
    text = unicodedata.normalize("NFKC", str(value or "")).replace("\u200b", "").strip()
    if not text:
        return None
    for reason, patterns in _RULES:
        if isinstance(patterns, tuple):
            if any(pattern.search(text) for pattern in patterns):
                return reason
        elif patterns.search(text):
            return reason
    return None
