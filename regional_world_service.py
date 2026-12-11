"""Dynamic regional conditions driven by the shared weekly world event.

The state is derived from the existing world_events row: no player save is
rewritten and no extra migration is required.
"""
import time
from datetime import datetime, timezone

from database import connect

EVENT_REGION_MAP = {
    "ashlands": "ashen_reach",
    "sunken": "drowned_coast",
    "solar": "sunfractured_frontier",
    "frost": "northern_wastes",
    "abyss": "forgotten_mires",
}

REGION_LABELS = {
    "ashen_reach": "Пепельные земли",
    "forgotten_mires": "Топи забвения",
    "sunfractured_frontier": "Рубеж расколотого солнца",
    "northern_wastes": "Северные пустоши",
    "drowned_coast": "Затонувшее побережье",
}


def _current_event_id(now):
    current = datetime.fromtimestamp(int(now), timezone.utc)
    return current.strftime("%G-W%V")


def get_regional_world_state(region_id, now=None):
    """Return a stable, player-independent condition and its gameplay modifiers."""
    if region_id not in REGION_LABELS:
        return None
    now = int(time.time() if now is None else now)
    base = {
        "region_id": region_id,
        "region_name": REGION_LABELS[region_id],
        "name": "Затишье перед бурей",
        "status": "quiet",
        "description": "В этой области пока не замечено крупных перемен.",
        "progress_percent": 0,
        "hazard_delta": 0,
        "loot_bonus_percent": 0,
        "event_active_here": False,
    }
    db = connect()
    try:
        try:
            event = db.execute(
                "SELECT * FROM world_events WHERE event_id=?",
                (_current_event_id(now),),
            ).fetchone()
        except Exception as exc:
            message = str(exc).lower()
            if "world_events" in message and ("no such table" in message or "does not exist" in message):
                return base
            raise
    finally:
        db.close()

    if not event or EVENT_REGION_MAP.get(event["region_id"]) != region_id:
        return base

    target = max(1, int(event["target_score"]))
    progress = max(0, min(100, int(int(event["current_score"]) * 100 / target)))
    result = dict(base)
    result.update({
        "name": event["name"],
        "progress_percent": progress,
        "event_active_here": event["status"] == "active",
    })
    if event["status"] == "completed":
        result.update({
            "name": "Регион стабилизирован",
            "status": "stabilized",
            "description": "Общий труд путников ослабил угрозу. Опасные встречи здесь случаются реже, а поиски приносят больше ценных находок.",
            "hazard_delta": -10,
            "loot_bonus_percent": 10,
        })
    elif event["status"] == "expired":
        result.update({
            "name": "Шрам незавершённого события",
            "status": "scarred",
            "description": "Разлом не удалось закрыть вовремя. Опасность усилилась, но в повреждённых местах можно найти редкие остатки энергии.",
            "hazard_delta": 10,
            "loot_bonus_percent": 5,
        })
    elif progress >= 75:
        result.update({
            "name": "Перелом наступает",
            "status": "turning",
            "description": "Общий прогресс почти достиг цели. Угроза отступает, и исследование становится немного выгоднее.",
            "hazard_delta": -5,
            "loot_bonus_percent": 5,
        })
    elif progress >= 25:
        result.update({
            "name": "Борьба за регион",
            "status": "contested",
            "description": "Путники сдерживают угрозу, но противодействие разлома ещё опасно.",
            "hazard_delta": 5,
        })
    else:
        result.update({
            "name": "Разлом набирает силу",
            "status": "surging",
            "description": "Угроза распространяется. Случайные опасные встречи здесь вероятнее обычного.",
            "hazard_delta": 10,
        })
    return result


TERRITORY_REGION_MAP = {
    "ashlands": "ashen_reach",
    "sunken": "drowned_coast",
    "solar": "sunfractured_frontier",
    "frost": "northern_wastes",
    "rift": "forgotten_mires",
}


def get_territory_control_effect(user_id, region_id):
    """Return the active player's guild control bonus for one world region."""
    if region_id not in REGION_LABELS:
        return {"controlled": False, "hazard_delta": 0, "loot_bonus_percent": 0}
    db = connect()
    try:
        try:
            membership = db.execute(
                "SELECT guild_id FROM guild_members WHERE user_id=?", (int(user_id),)
            ).fetchone()
            if not membership:
                return {"controlled": False, "hazard_delta": 0, "loot_bonus_percent": 0}
            territory_ids = [territory_id for territory_id, mapped_region in TERRITORY_REGION_MAP.items()
                             if mapped_region == region_id]
            if not territory_ids:
                return {"controlled": False, "hazard_delta": 0, "loot_bonus_percent": 0}
            placeholders = ",".join("?" for _ in territory_ids)
            owned = db.execute(
                f"SELECT COUNT(*) AS n FROM guild_territories WHERE owner_guild_id=? "
                f"AND territory_id IN ({placeholders})",
                (membership["guild_id"], *territory_ids),
            ).fetchone()["n"]
        except Exception as exc:
            message = str(exc).lower()
            if ("guild_members" in message or "guild_territories" in message) and (
                "no such table" in message or "does not exist" in message
            ):
                return {"controlled": False, "hazard_delta": 0, "loot_bonus_percent": 0}
            raise
        controlled = int(owned) > 0
        return {
            "controlled": controlled,
            "hazard_delta": -5 if controlled else 0,
            "loot_bonus_percent": 5 if controlled else 0,
        }
    finally:
        db.close()
