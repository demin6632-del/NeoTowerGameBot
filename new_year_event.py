"""Helsinki-local, time-limited New Year event window for NEXUS."""
from datetime import datetime
from zoneinfo import ZoneInfo

HELSINKI = ZoneInfo("Europe/Helsinki")
NEW_YEAR_START = datetime(2027, 1, 1, 0, 0, tzinfo=HELSINKI)
NEW_YEAR_END = datetime(2027, 1, 1, 0, 30, tzinfo=HELSINKI)


def new_year_event_active(now=None):
    current = now or datetime.now(HELSINKI)
    if current.tzinfo is None:
        current = current.replace(tzinfo=HELSINKI)
    else:
        current = current.astimezone(HELSINKI)
    return NEW_YEAR_START <= current < NEW_YEAR_END


def new_year_notice_for_time(now=None):
    current = now or datetime.now(HELSINKI)
    if current.tzinfo is None:
        current = current.replace(tzinfo=HELSINKI)
    else:
        current = current.astimezone(HELSINKI)
    if current.year == 2026 and current.month == 12 and current.day == 31 and current.hour == 23 and current.minute >= 50:
        return ("new_year_countdown",
                "🔔 ПОЛНОЧЬ НАД БЕЗДНОЙ\n\nЧерез 10 минут в Затерянном зимнем святилище пробудится древний колокол. Встреть Новый год в NEXUS! В 00:00 по времени Хельсинки отправляйся к маяку (X:0, Y:-2). Праздничный алтарь будет доступен только 30 минут.")
    if current.year == 2027 and current.month == 1 and current.day == 1 and current.hour == 0 and current.minute < 1:
        return ("new_year_midnight",
                "✨ С НОВЫМ 2027 ГОДОМ, ПУТЕШЕСТВЕННИК!\n\nКолокол Бездны пробудился! Пусть новый год принесёт тебе силу, удачу и новые открытия! 🎁 Твой новогодний подарок автоматически начисляется персонажу: +120 XP, +100 кредитов и ❄️ Снежные осколки ×5. Загляни в Затерянное зимнее святилище (X:0, Y:-2), чтобы увидеть праздничную сцену у древнего колокола. Алтарь открыт до 00:30 по времени Хельсинки.")
    if current.year == 2027 and current.month == 1 and current.day == 1 and current.hour == 0 and current.minute == 20:
        return ("new_year_last_call",
                "⏳ ПОСЛЕДНИЕ 10 МИНУТ!\n\nПраздничный алтарь в Затерянном зимнем святилище закроется в 00:30 по времени Хельсинки. Если ещё не забрал новогодний подарок, поспеши к маяку (X:0, Y:-2)!")
    return None
