"""Per-player local-time delivery for NEXUS calendar and New Year notifications."""
import asyncio
import logging
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNotFound

from database import connect, grant_reward_once
from new_year_event import DEFAULT_TIMEZONE, new_year_notice_for_time
from timezone_preferences import (
    get_player_timezone,
    mark_timezone_prompt_sent,
    timezone_picker_keyboard,
    timezone_picker_text,
    timezone_prompt_was_sent,
)

logger = logging.getLogger("neotower.winter_notifications")

POLL_SECONDS = 10
LOCAL_DAILY_NOTICE_HOUR = 9


def _events_for_date(today: date):
    events = {
        date(2026, 12, 30): (
            "winter_start",
            "❄️ NEXUS: WINTER OF ABYSS НАЧАЛОСЬ!\\n\\nЗимнее событие уже открыто. Отправляйся в Затерянное зимнее святилище (X:0, Y:-2), пробуди древний маяк и начни зимнее приключение. Кампания продлится до 14 января!",
        ),
        date(2027, 1, 15): (
            "winter_grace_day",
            "⏳ ПОСЛЕДНИЙ ДЕНЬ WINTER OF ABYSS\\n\\nСегодня, 15 января, можно завершить уже начатые зимние задания и забрать награды. Новые главы и активности больше не запускаются. Не забудь завершить своё приключение!",
        ),
        date(2027, 1, 16): (
            "winter_event_closed",
            "🌑 ЗИМНЕЕ СОБЫТИЕ ЗАВЕРШЕНО\\n\\nWINTER OF ABYSS завершилось. Все полученные предметы, снежные осколки и награды остаются у твоего персонажа. Благодарим за участие в зимней кампании NEXUS!",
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
            "\\n\\n⚔️ Сегодня открывается финальная глава. После её условий тебя ждёт финальный босс — Сердце зимы."
            if day == 14 else ""
        )
        return [(
            f"winter_chapter_{day:02d}",
            f"📜 ОТКРЫТА ГЛАВА {day}/14 — «{name}»\\n\\nНовая глава зимней кампании уже доступна! Возвращайся в Затерянное зимнее святилище (X:0, Y:-2), чтобы принять следующее поручение. Пропущенные главы можно наверстать по порядку.{suffix}",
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


async def _deliver_to_user(bot, event_key, message, user_id):
    if _was_sent(event_key, user_id):
        return
    try:
        if event_key == "new_year_midnight":
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, "new_year_midnight_claimed",
                120, 100, item="snowflake_shard", item_quantity=5
            )
            if not granted:
                message = message.replace(
                    "Твой новогодний подарок автоматически начисляется персонажу:",
                    "Твой новогодний подарок уже был получен ранее:",
                )
        await bot.send_message(user_id, message)
        _mark_sent(event_key, user_id)
        await asyncio.sleep(0.05)
    except (TelegramForbiddenError, TelegramNotFound, TelegramBadRequest) as exc:
        logger.info("Notice %s skipped for user %s: %s", event_key, user_id, type(exc).__name__)
        _mark_sent(event_key, user_id)
    except Exception:
        logger.exception("Notice %s failed for user %s; will retry", event_key, user_id)


async def _deliver_event(bot, event_key, message):
    """Compatibility helper: deliver one event to every registered player."""
    for user_id in _player_ids():
        await _deliver_to_user(bot, event_key, message, user_id)


async def _deliver_timezone_setup_prompts(bot, player_ids=None, timezone_by_user=None):
    for user_id in (_player_ids() if player_ids is None else player_ids):
        timezone_name = (timezone_by_user.get(user_id) if timezone_by_user is not None
                         else get_player_timezone(user_id))
        if timezone_name or timezone_prompt_was_sent(user_id):
            continue
        try:
            await bot.send_message(
                user_id,
                "🕒 НАСТРОЙ МЕСТНОЕ ВРЕМЯ NEXUS\\n\\n"
                "Мы обновляем систему уведомлений: теперь календарные сообщения, напоминания "
                "и новогодние подарки будут приходить по времени твоего региона. "
                "Выбери часовой пояс кнопкой ниже. До выбора продолжает действовать прежнее расписание. "
                "Изменить выбор позже можно командой /timezone.",
                reply_markup=timezone_picker_keyboard(),
            )
            mark_timezone_prompt_sent(user_id)
            await asyncio.sleep(0.05)
        except (TelegramForbiddenError, TelegramNotFound, TelegramBadRequest) as exc:
            logger.info("Timezone setup prompt skipped for user %s: %s", user_id, type(exc).__name__)
            mark_timezone_prompt_sent(user_id)
        except Exception:
            logger.exception("Timezone setup prompt failed for user %s; will retry", user_id)


async def _deliver_player_schedule(bot, now_utc, player_ids=None, timezone_by_user=None):
    utc_today = now_utc.date()
    for user_id in (_player_ids() if player_ids is None else player_ids):
        timezone_name = (timezone_by_user.get(user_id) if timezone_by_user is not None
                         else get_player_timezone(user_id))
        if timezone_name:
            local_now = now_utc.astimezone(ZoneInfo(timezone_name))
            # Daily campaign notices are delivered at 09:00 local time. If a
            # region is ahead of UTC, wait until the corresponding game date
            # has actually opened on the server before announcing it.
            if local_now.hour >= LOCAL_DAILY_NOTICE_HOUR and local_now.date() <= utc_today:
                for event_key, message in _events_for_date(local_now.date()):
                    await _deliver_to_user(bot, event_key, message, user_id)
            local_notice = new_year_notice_for_time(local_now, timezone_name)
        else:
            # Existing players keep the previous schedule until they choose a zone:
            # UTC calendar notices and Helsinki New Year timing.
            for event_key, message in _events_for_date(utc_today):
                await _deliver_to_user(bot, event_key, message, user_id)
            local_notice = new_year_notice_for_time(now_utc, DEFAULT_TIMEZONE)
        if local_notice:
            await _deliver_to_user(bot, local_notice[0], local_notice[1], user_id)


def _needs_precise_poll(now_utc, timezone_names):
    """Use one-second polling only around each configured region's midnight notices."""
    if not timezone_names:
        return False
    if not (
        datetime(2026, 12, 30, tzinfo=timezone.utc)
        <= now_utc
        < datetime(2027, 1, 3, tzinfo=timezone.utc)
    ):
        return False
    for timezone_name in timezone_names:
        local_now = now_utc.astimezone(ZoneInfo(timezone_name))
        if (
            local_now.date().isoformat() == "2026-12-31"
            and local_now.hour == 23
            and local_now.minute == 59
            and local_now.second >= 50
        ):
            return True
        if (
            local_now.date().isoformat() == "2027-01-01"
            and local_now.hour == 0
            and local_now.minute in {0, 20}
        ):
            return True
    return False


async def winter_notification_loop(bot):
    """Deliver scheduled notices once per player, using that player's local calendar."""
    while True:
        precise_poll = False
        try:
            now_utc = datetime.now(timezone.utc)
            player_ids = _player_ids()
            timezone_by_user = {
                user_id: get_player_timezone(user_id)
                for user_id in player_ids
            }
            await _deliver_timezone_setup_prompts(bot, player_ids, timezone_by_user)
            await _deliver_player_schedule(bot, now_utc, player_ids, timezone_by_user)
            timezone_names = {
                timezone_name or DEFAULT_TIMEZONE
                for timezone_name in timezone_by_user.values()
            }
            precise_poll = _needs_precise_poll(now_utc, timezone_names)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Winter notification scheduler iteration failed")

        await asyncio.sleep(1 if precise_poll else POLL_SECONDS)
