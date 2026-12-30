"""Local-time New Year event windows for each NEXUS player."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Europe/Helsinki"


def _local_now(now=None, timezone_name=None):
    if timezone_name:
        zone = ZoneInfo(timezone_name)
    elif now is not None and now.tzinfo is not None:
        zone = now.tzinfo
    else:
        zone = ZoneInfo(DEFAULT_TIMEZONE)
    current = now or datetime.now(zone)
    if current.tzinfo is None:
        return current.replace(tzinfo=zone)
    return current.astimezone(zone)


def new_year_event_active(now=None, timezone_name=None):
    current = _local_now(now, timezone_name)
    if current.date() != date(2027, 1, 1):
        return False
    start = datetime(2027, 1, 1, 0, 0, tzinfo=current.tzinfo)
    end = datetime(2027, 1, 1, 0, 30, tzinfo=current.tzinfo)
    return start <= current < end


def new_year_notice_for_time(now=None, timezone_name=None):
    current = _local_now(now, timezone_name)
    if current.year == 2026 and current.month == 12 and current.day == 31 and current.hour == 23 and current.minute >= 50:
        return (
            "new_year_countdown",
            "🔔 ПОЛНОЧЬ НАД БЕЗДНОЙ\\n\\nЧерез 10 минут в Затерянном зимнем святилище пробудится древний колокол. Встреть Новый год в NEXUS! Ровно в 00:00 по твоему местному времени персонаж получит праздничный подарок. Алтарь в святилище (X:0, Y:-2) будет доступен 30 минут.",
        )
    if current.year == 2027 and current.month == 1 and current.day == 1 and current.hour == 0 and current.minute < 1:
        return (
            "new_year_midnight",
            "✨ С НОВЫМ ГОДОМ, ПУТЕШЕСТВЕННИК!\\n\\nКолокол Бездны пробудился! Пусть новый год принесёт тебе силу, удачу и новые открытия! 🎁 Твой новогодний подарок автоматически начисляется персонажу: +120 XP, +100 кредитов и ❄️ Снежные осколки ×5. Загляни в Затерянное зимнее святилище (X:0, Y:-2), чтобы увидеть праздничную сцену у древнего колокола. Алтарь открыт до 00:30 по твоему местному времени.",
        )
    if current.year == 2027 and current.month == 1 and current.day == 1 and current.hour == 0 and current.minute == 20:
        return (
            "new_year_last_call",
            "⏳ ПОСЛЕДНИЕ 10 МИНУТ!\\n\\nПраздничный алтарь в Затерянном зимнем святилище закроется в 00:30 по твоему местному времени. Если хочешь увидеть праздничную сцену, отправляйся к маяку (X:0, Y:-2)!",
        )
    return None
