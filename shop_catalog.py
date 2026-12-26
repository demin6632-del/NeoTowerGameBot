"""Single source of truth for the existing Telegram and Mini App shop."""
from inventory import ITEMS

SHOP_PRICES = {
    "steel_armor": 500,
    "health_potion": 100,
    "steel_sword": 1200,
    "reinforced_armor": 1200,
    "abyss_blade": 3000,
    "guardian_armor": 3000,
    "hunter_blade": 900,
    "runic_saber": 1800,
    "storm_halberd": 3200,
    "dragon_fang": 4800,
    "void_reaper": 7500,
    "scout_armor": 900,
    "rune_plate": 1800,
    "storm_guard": 3200,
    "dragon_scale": 4800,
    "void_aegis": 7500,
    "iron_helm": 450, "abyss_helm": 4200,
    "tower_shield": 850, "guardian_shield": 3900,
    "scout_gloves": 700, "titan_gauntlets": 3600,
    "swift_boots": 650, "void_boots": 5200,
    "warrior_ring": 1500, "abyss_ring": 6500,
    "old_amulet": 1700, "heart_amulet": 4300,
    "abyss_artifact": 8000,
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
    "клинок_охотника": "hunter_blade",
    "руническая_сабля": "runic_saber",
    "алебарда_бури": "storm_halberd",
    "клык_дракона": "dragon_fang",
    "жнец_пустоты": "void_reaper",
    "доспех_разведчика": "scout_armor",
    "рунический_панцирь": "rune_plate",
    "броня_грозового_стража": "storm_guard",
    "чешуйчатый_доспех": "dragon_scale",
    "эгида_пустоты": "void_aegis",
    "железный_шлем": "iron_helm", "шлем_бездны": "abyss_helm",
    "башенный_щит": "tower_shield", "щит_стража": "guardian_shield",
    "перчатки_разведчика": "scout_gloves", "рукавицы_титана": "titan_gauntlets",
    "сапоги_странника": "swift_boots", "сапоги_пустоты": "void_boots",
    "кольцо_бойца": "warrior_ring", "кольцо_бездны": "abyss_ring",
    "древний_амулет": "old_amulet", "амулет_живого_сердца": "heart_amulet",
    "артефакт_бездны": "abyss_artifact",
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
            "rarity": ITEMS[item_id].get("rarity", "common"),
            "rarity_label": ITEMS[item_id].get("rarity_label", "ОБЫЧНЫЙ"),
            "owned": counts.get(item_id, 0),
            "damage": ITEMS[item_id].get("damage"),
            "armor": ITEMS[item_id].get("armor"),
            "heal": ITEMS[item_id].get("heal"),
            "crit_chance": ITEMS[item_id].get("crit_chance", 0),
            "lifesteal": ITEMS[item_id].get("lifesteal", 0),
            "dodge_chance": ITEMS[item_id].get("dodge_chance", 0),
        }
        for item_id, price in SHOP_PRICES.items()
    ]
