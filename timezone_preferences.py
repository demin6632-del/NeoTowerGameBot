"""Per-player IANA timezone preferences for local NEXUS notifications."""
from datetime import datetime
from zoneinfo import ZoneInfo, available_timezones

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from database import connect


TIMEZONE_GROUPS = {
    "russia": [
        ("Калининград · UTC+2", "Europe/Kaliningrad"),
        ("Москва · UTC+3", "Europe/Moscow"),
        ("Волгоград · UTC+3", "Europe/Volgograd"),
        ("Самара · UTC+4", "Europe/Samara"),
        ("Екатеринбург · UTC+5", "Asia/Yekaterinburg"),
        ("Омск · UTC+6", "Asia/Omsk"),
        ("Новосибирск · UTC+7", "Asia/Novosibirsk"),
        ("Барнаул · UTC+7", "Asia/Barnaul"),
        ("Красноярск · UTC+7", "Asia/Krasnoyarsk"),
        ("Томск · UTC+7", "Asia/Tomsk"),
        ("Иркутск · UTC+8", "Asia/Irkutsk"),
        ("Чита · UTC+9", "Asia/Chita"),
        ("Якутск · UTC+9", "Asia/Yakutsk"),
        ("Владивосток · UTC+10", "Asia/Vladivostok"),
        ("Магадан · UTC+11", "Asia/Magadan"),
        ("Южно-Сахалинск · UTC+11", "Asia/Sakhalin"),
        ("Петропавловск-Камчатский · UTC+12", "Asia/Kamchatka"),
        ("Анадырь · UTC+12", "Asia/Anadyr"),
    ],
    "europe": [
        ("Лондон", "Europe/London"),
        ("Париж / Берлин / Рим", "Europe/Paris"),
        ("Хельсинки / Рига / Таллин", "Europe/Helsinki"),
        ("Киев", "Europe/Kyiv"),
        ("Стамбул", "Europe/Istanbul"),
        ("Минск", "Europe/Minsk"),
    ],
    "asia": [
        ("Дубай", "Asia/Dubai"),
        ("Ташкент", "Asia/Tashkent"),
        ("Алматы", "Asia/Almaty"),
        ("Дели", "Asia/Kolkata"),
        ("Бангкок / Джакарта", "Asia/Bangkok"),
        ("Сингапур", "Asia/Singapore"),
        ("Токио / Сеул", "Asia/Tokyo"),
        ("Шанхай / Пекин", "Asia/Shanghai"),
    ],
    "americas": [
        ("Нью-Йорк / Торонто", "America/New_York"),
        ("Чикаго", "America/Chicago"),
        ("Денвер", "America/Denver"),
        ("Лос-Анджелес / Ванкувер", "America/Los_Angeles"),
        ("Сан-Паулу", "America/Sao_Paulo"),
        ("Мехико", "America/Mexico_City"),
    ],
    "africa": [
        ("Каир", "Africa/Cairo"),
        ("Найроби", "Africa/Nairobi"),
        ("Йоханнесбург", "Africa/Johannesburg"),
        ("Лагос", "Africa/Lagos"),
    ],
    "oceania": [
        ("Перт", "Australia/Perth"),
        ("Сидней / Мельбурн", "Australia/Sydney"),
        ("Окленд", "Pacific/Auckland"),
    ],
}


GROUP_LABELS = {
    "russia": "🇷🇺 Россия",
    "europe": "🇪🇺 Европа",
    "asia": "🌏 Азия",
    "americas": "🌎 Северная и Южная Америка",
    "africa": "🌍 Африка",
    "oceania": "🌏 Австралия и Океания",
}


def init_timezone_storage():
    db = connect()
    try:
        db.execute(
            """CREATE TABLE IF NOT EXISTS player_timezones (
                user_id BIGINT PRIMARY KEY,
                timezone TEXT NOT NULL,
                updated_at BIGINT NOT NULL
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS timezone_prompt_deliveries (
                user_id BIGINT PRIMARY KEY,
                sent_at BIGINT NOT NULL
            )"""
        )
        db.commit()
    finally:
        db.close()


def valid_timezone(timezone_name):
    if not isinstance(timezone_name, str) or timezone_name not in available_timezones():
        return False
    try:
        ZoneInfo(timezone_name)
        return True
    except (KeyError, ValueError):
        return False


def get_player_timezone(user_id):
    db = connect()
    try:
        try:
            row = db.execute(
                "SELECT timezone FROM player_timezones WHERE user_id=?",
                (int(user_id),),
            ).fetchone()
        except Exception as exc:
            # Older test databases and interrupted first-start migrations may not
            # have the preferences table yet; retain the legacy timezone safely.
            message = str(exc).lower()
            if "no such table" in message or "does not exist" in message:
                return None
            raise
        return row["timezone"] if row else None
    finally:
        db.close()


def set_player_timezone(user_id, timezone_name):
    if not valid_timezone(timezone_name):
        return False
    db = connect()
    try:
        db.execute(
            """INSERT INTO player_timezones(user_id,timezone,updated_at)
               VALUES(?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET
                   timezone=excluded.timezone,
                   updated_at=excluded.updated_at""",
            (int(user_id), timezone_name, int(datetime.now().timestamp())),
        )
        db.commit()
        return True
    finally:
        db.close()


def timezone_picker_keyboard(group=None):
    if group is None:
        rows = [
            [InlineKeyboardButton(text=GROUP_LABELS[key], callback_data=f"timezone:group:{key}")]
            for key in GROUP_LABELS
        ]
        rows.append([InlineKeyboardButton(text="🌐 Ввести часовой пояс вручную", callback_data="timezone:manual")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    entries = TIMEZONE_GROUPS.get(group)
    if not entries:
        return timezone_picker_keyboard()
    rows = []
    for index in range(0, len(entries), 2):
        pair = entries[index:index + 2]
        rows.append([
            InlineKeyboardButton(text=label, callback_data=f"timezone:set:{zone}")
            for label, zone in pair
        ])
    rows.append([InlineKeyboardButton(text="◀ К регионам", callback_data="timezone:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def timezone_picker_text(current_timezone=None, manual=False):
    if manual:
        return (
            "🌐 ВВОД ЧАСОВОГО ПОЯСА\n\n"
            "Отправь IANA-идентификатор своего часового пояса отдельным сообщением. "
            "Например: /timezone Europe/Moscow или /timezone Asia/Vladivostok.\n"
            "Список всех поддерживаемых идентификаторов: https://en.wikipedia.org/wiki/List_of_tz_database_time_zones"
        )
    if current_timezone:
        return (
            "🕒 ЧАСОВОЙ ПОЯС СОХРАНЁН\n\n"
            f"Сейчас выбран: {current_timezone}.\n"
            "Все запланированные игровые уведомления будут приходить по местному времени этого региона. "
            "Изменить выбор можно командой /timezone."
        )
    return (
        "🕒 НАСТРОЙКА МЕСТНОГО ВРЕМЕНИ\n\n"
        "Выбери свой регион. NEXUS будет отправлять календарные уведомления, напоминания "
        "и новогодние подарки по местному времени.\n"
        "Персонаж и игровой прогресс не изменятся."
    )


def timezone_prompt_was_sent(user_id):
    db = connect()
    try:
        row = db.execute(
            "SELECT 1 AS sent FROM timezone_prompt_deliveries WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        return bool(row)
    finally:
        db.close()


def mark_timezone_prompt_sent(user_id):
    db = connect()
    try:
        db.execute(
            """INSERT INTO timezone_prompt_deliveries(user_id,sent_at)
               VALUES(?,?) ON CONFLICT(user_id) DO NOTHING""",
            (int(user_id), int(datetime.now().timestamp())),
        )
        db.commit()
    finally:
        db.close()
