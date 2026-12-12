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

# Common Russian profanity and insults. Roots cover ordinary inflections and
# compounds; keep this separate from topic filters to avoid flagging neutral
# words such as a standalone mention of politics.
_PROFANITY_PATTERN = re.compile(
    r"(?<!\w)(?:"
    r"идиот\w*|дебил\w*|мраз\w*|урод\w*|тупиц\w*|ничтожество|"
    r"мудак\w*|мудил\w*|мудозвон\w*|козел\w*|козёл\w*|"
    r"су[чч]к\w*|сук\w*|сволоч\w*|гнид\w*|"
    r"бляд\w*|блят\w*|блять\w*|бля\w*|"
    r"хуй\w*|хуятин\w*|хуйн\w*|хует\w*|хуев\w*|хуёв\w*|хуесос\w*|"
    r"нахуй\w*|похуй\w*|"
    r"пизд\w*|пизд[её]ц\w*|"
    r"пидор\w*|пидар\w*|пидорас\w*|пидораст\w*|пиборас\w*|пибораст\w*|"
    r"еба\w*|ёба\w*|ебл\w*|ёбл\w*|"
    r"заеб\w*|наеб\w*|выеб\w*|уеб\w*|съеб\w*|поеб\w*|"
    r"говн\w*|дерьм\w*|залуп\w*|шлюх\w*"
    r")(?!\w)",
    re.I,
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
    ("Оскорбления и нецензурная лексика запрещены", _PROFANITY_PATTERN),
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
