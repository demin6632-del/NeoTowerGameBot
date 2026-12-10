"""Conservative text screening for player feedback.

Media is never auto-approved by this module: image/video attachments must be
reviewed by the administrator before being treated as ordinary feedback.
"""
import re
import unicodedata

_RULES = (
    ("Политические обсуждения в обратной связи запрещены", re.compile(
        r"(?<!\w)(?:политик\w*|выборы|выборах|избирательн\w*|президент\w*|депутат\w*|парти\w*|"
        r"правительств\w*|государственн\w* дум\w*|кандидат\w*|"
        r"путин\w*|трамп\w*|байден\w*|макрон\w*|зеленск\w*)(?!\w)", re.I)),
    ("Угрозы и призывы к насилию запрещены", re.compile(
        r"(?:убью|убить|убей|пристрелю|взорву|сожгу|найду и расправ|"
        r"угрожаю|угроза расправ|желаю смерти|смерть всем)", re.I)),
    ("Оскорбления и травля запрещены", re.compile(
        r"(?<!\w)(?:идиот\w*|дебил\w*|мраз\w*|урод\w*|"
        r"тупиц\w*|ничтожество|сука|бляд\w*|хуй\w*|пизд\w*)(?!\w)", re.I)),
    ("Разжигание ненависти запрещено", re.compile(
        r"(?:уничтожить всех|убивать всех|нелюди|рас\w* высш\w*|"
        r"ненавижу всех [а-яё]+)", re.I)),
)


def inspect_feedback_text(value):
    """Return a clear reason for obvious rule violations, otherwise None.

    Ambiguous cases are intentionally not punished automatically.
    """
    text = unicodedata.normalize("NFKC", str(value or "")).replace("\u200b", "").strip()
    if not text:
        return None
    for reason, pattern in _RULES:
        if pattern.search(text):
            return reason
    return None
