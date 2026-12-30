"""Scheduled, idempotent Telegram notices for the NEXUS Winter of Abyss event."""
import asyncio
import logging
from datetime import date, datetime, timezone
from new_year_event import new_year_notice_for_time

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNotFound

from database import connect, grant_reward_once
from new_year_event import HELSINKI

logger = logging.getLogger("neotower.winter_notifications")

POLL_SECONDS = 10

def _events_for_date(today: date):
    events = {
        date(2026, 12, 30): (
            "winter_start",
            "❄️ NEXUS: WINTER OF ABYSS НАЧАЛОСЬ!\n\nЗимнее событие уже открыто. Отправляйся в Затерянное зимнее святилище (X:0, Y:-2), пробуди древний маяк и начни зимнее приключение. Кампания продлится до 14 января!",
        ),
        date(2027, 1, 15): (
            "winter_grace_day",
            "⏳ ПОСЛЕДНИЙ ДЕНЬ WINTER OF ABYSS\n\nСегодня, 15 января, можно завершить уже начатые зимние задания и забрать награды. Новые главы и активности больше не запускаются. Не забудь завершить своё приключение!",
        ),
        date(2027, 1, 16): (
            "winter_event_closed",
            "🌑 ЗИМНЕЕ СОБЫТИЕ ЗАВЕРШЕНО\n\nWINTER OF ABYSS завершилось. Все полученные предметы, снежные осколки и награды остаются у твоего персонажа. Благодарим за участие в зимней кампании NEXUS!",
        ),
    }
    if today in events:
        return [events[today]]
    if date(2027, 1, 1) <= today <= date(2027, 1, 14):
        day = (today - date(2027, 1, 1)).days + 1
        chapter_names = (
            "След подо льдом", "Погасшая станция", "Голоса дозорных",
            "Треснувшая печать", "Осколок памяти", "Путь через метель",
            "Сторожевой костёр", "Сердце ледника", "Долг стража",
            "Зеркало бури", "Ключ к источнику", "Последний дозор",
            "Врата ледяной бури", "Сердце зимы",
        )
        name = chapter_names[day - 1]
        suffix = (
            "\n\n⚔️ Сегодня открывается финальная глава. После её условий тебя ждёт финальный босс — Сердце зимы."
            if day == 14 else ""
        )
        return [(
            f"winter_chapter_{day:02d}",
            f"📜 ОТКРЫТА ГЛАВА {day}/14 — «{name}»\n\nНовая глава зимней кампании уже доступна! Возвращайся в Затерянное зимнее святилище (X:0, Y:-2), чтобы принять следующее поручение. Пропущенные главы можно наверстать по порядку.{suffix}",
        )]
    return []


def init_winter_notification_storage():
    db = connect()
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS winter_notification_deliveries (
            event_key TEXT NOT NULL,
            user_id BIGINT NOT NULL,
            sent_at BIGINT NOT NULL,
            PRIMARY KEY(event_key, user_id)
        )""")
        db.commit()
    finally:
        db.close()


def _player_ids():
    db = connect()
    try:
        rows = db.execute(
            "SELECT id FROM players WHERE hero IS NOT NULL AND TRIM(hero) <> '' ORDER BY id"
        ).fetchall()
        return [int(row["id"]) for row in rows]
    finally:
        db.close()


def _was_sent(event_key, user_id):
    db = connect()
    try:
        row = db.execute(
            "SELECT 1 AS sent FROM winter_notification_deliveries WHERE event_key=? AND user_id=?",
            (event_key, int(user_id)),
        ).fetchone()
        return bool(row)
    finally:
        db.close()


def _mark_sent(event_key, user_id):
    db = connect()
    try:
        db.execute(
            "INSERT INTO winter_notification_deliveries(event_key,user_id,sent_at) VALUES(?,?,?) ON CONFLICT(event_key,user_id) DO NOTHING",
            (event_key, int(user_id), int(datetime.now(timezone.utc).timestamp())),
        )
        db.commit()
    finally:
        db.close()


async def _deliver_event(bot, event_key, message):
    for user_id in _player_ids():
        if _was_sent(event_key, user_id):
            continue
        try:
            if event_key == "new_year_midnight":
                # Shared one-time flag prevents altar and automatic delivery from duplicating the gift.
                await asyncio.to_thread(
                    grant_reward_once, user_id, "new_year_midnight_claimed",
                    120, 100, item="snowflake_shard", item_quantity=5
                )
            await bot.send_message(user_id, message)
            _mark_sent(event_key, user_id)
            await asyncio.sleep(0.05)
        except (TelegramForbiddenError, TelegramNotFound, TelegramBadRequest) as exc:
            # The player blocked the bot or the chat is no longer reachable.
            logger.info("Winter notice %s skipped for user %s: %s", event_key, user_id, type(exc).__name__)
            _mark_sent(event_key, user_id)
        except Exception:
            # Transient failures remain unmarked and are retried on the next poll.
            logger.exception("Winter notice %s failed for user %s; will retry", event_key, user_id)


async def winter_notification_loop(bot):
    """Send only the notice matching today's UTC date, at most once per player."""
    while True:
        try:
            today = datetime.now(timezone.utc).date()
            for event_key, message in _events_for_date(today):
                await _deliver_event(bot, event_key, message)
            local_notice = new_year_notice_for_time()
            if local_notice:
                await _deliver_event(bot, *local_notice)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Winter notification scheduler iteration failed")
        local_now = datetime.now(HELSINKI)
        precise_window = (
            (local_now.year == 2026 and local_now.month == 12 and local_now.day == 31
             and local_now.hour == 23 and local_now.minute == 59 and local_now.second >= 50)
            or (local_now.year == 2027 and local_now.month == 1 and local_now.day == 1
                and local_now.hour == 0 and local_now.minute <= 1)
        )
        await asyncio.sleep(1 if precise_window else POLL_SECONDS)
