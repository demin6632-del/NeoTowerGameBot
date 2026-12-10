"""Single source of truth for the existing Telegram and Mini App shop."""
from inventory import ITEMS

SHOP_PRICES = {
    "steel_armor": 500,
    "health_potion": 100,
    "steel_sword": 1200,
    "reinforced_armor": 1200,
    "abyss_blade": 3000,
    "guardian_armor": 3000,
}

ITEM_ALIASES = {
    "меч": "iron_sword",
    "железный_меч": "iron_sword",
    "стальной_меч": "steel_sword",
    "клинок": "steel_sword",
    "клинок_бездны": "abyss_blade",
    "броня": "steel_armor",
    "стальная_броня": "steel_armor",
    "усиленная_броня": "reinforced_armor",
    "доспех_стража": "guardian_armor",
    "зелье": "health_potion",
    "зелье_здоровья": "health_potion",
}


def resolve_item_id(value):
    """Normalize a Telegram shop argument or return an unchanged item ID."""
    normalized = (value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return ITEM_ALIASES.get(normalized, normalized)


def serialize_shop_catalog(inventory):
    """Return server-priced shop entries with current ownership counts."""
    counts = {}
    for item_id in inventory:
        counts[item_id] = counts.get(item_id, 0) + 1

    return [
        {
            "id": item_id,
            "name": ITEMS[item_id]["name"],
            "type": ITEMS[item_id]["type"],
            "price": price,
            "sell_price": price // 2,
            "owned": counts.get(item_id, 0),
            "damage": ITEMS[item_id].get("damage"),
            "armor": ITEMS[item_id].get("armor"),
            "heal": ITEMS[item_id].get("heal"),
        }
        for item_id, price in SHOP_PRICES.items()
    ]
