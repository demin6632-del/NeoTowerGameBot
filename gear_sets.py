"""Equipment set rules for NEXUS: Tower Regalia."""
from inventory import ITEMS

SET_ID = "tower_regalia"
SET_NAME = "Пять регалий Башни"
SET_ITEMS = (
    "ash_maw_helm",
    "bone_king_robe",
    "golemheart_shield",
    "mistwalker_boots",
    "dragonheart_ring",
)
SET_ITEM_TO_ID = {item_id: SET_ID for item_id in SET_ITEMS}

SET_BONUSES = {
    2: {"label": "Закалка трофеями", "description": "+3 к урону"},
    3: {"label": "Непоколебимая защита", "description": "+5 к защите"},
    5: {"label": "Эгида пяти регалий", "description": "Первый полученный удар в каждом бою ослабляется на 30%"},
}


def active_set_bonus(equipment, flags=None):
    """Calculate bonuses from equipped, owned-by-slot set pieces with durability."""
    from crafting_service import durability_for_item

    equipped = {item for item in (equipment or "").split(",") if item in ITEMS}
    flags = flags or []
    active = [
        item_id for item_id in SET_ITEMS
        if item_id in equipped and durability_for_item(item_id, flags)["current"] > 0
    ]
    count = len(active)
    return {
        "id": SET_ID,
        "name": SET_NAME,
        "pieces": count,
        "total": len(SET_ITEMS),
        "items": active,
        "damage": 3 if count >= 2 else 0,
        "armor": 5 if count >= 3 else 0,
        "first_hit_reduction": 0.30 if count >= 5 else 0.0,
        "bonuses": [
            {"threshold": threshold, **bonus, "active": count >= threshold}
            for threshold, bonus in SET_BONUSES.items()
        ],
    }


def equipment_set_overview(equipment, flags=None):
    """Return display-safe set progress for Telegram and Mini App."""
    from crafting_service import durability_for_item

    equipped = {item for item in (equipment or "").split(",") if item in ITEMS}
    flags = flags or []
    pieces = []
    for item_id in SET_ITEMS:
        item = ITEMS[item_id]
        durability = durability_for_item(item_id, flags)
        pieces.append({
            "id": item_id,
            "name": item["name"],
            "equipped": item_id in equipped and durability["current"] > 0,
            "broken": durability["current"] <= 0,
        })
    active = sum(1 for piece in pieces if piece["equipped"])
    bonuses = [
        {"threshold": threshold, **bonus, "active": active >= threshold}
        for threshold, bonus in SET_BONUSES.items()
    ]
    next_bonus = next((bonus for bonus in bonuses if not bonus["active"]), None)
    return [{
        "id": SET_ID,
        "name": SET_NAME,
        "equipped_pieces": active,
        "total_pieces": len(SET_ITEMS),
        "pieces": pieces,
        "bonuses": bonuses,
        "next_bonus": next_bonus,
    }]


def equipment_set_text(equipment, flags=None):
    overview = equipment_set_overview(equipment, flags)[0]
    lines = [
        f"🏅 {overview['name']}: {overview['equipped_pieces']}/{overview['total_pieces']}",
    ]
    for bonus in overview["bonuses"]:
        status = "✅" if bonus["active"] else "🔒"
        lines.append(f"{status} {bonus['threshold']} части — {bonus['description']}")
    return "\n".join(lines)
