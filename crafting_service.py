"""Transactional crafting recipes for permanent equipment."""
from collections import Counter

from database import connect, get_inventory
from inventory import ITEMS


RECIPES = {
    "steel_sword": {
        "name": "Стальной клинок",
        "description": "Надёжный клинок для первых серьёзных походов.",
        "materials": {"scrap_metal": 3, "beast_hide": 1},
    },
    "reinforced_armor": {
        "name": "Усиленная броня",
        "description": "Укреплённый комплект с дополнительной защитой.",
        "materials": {"scrap_metal": 3, "beast_hide": 3},
    },
    "abyss_blade": {
        "name": "Клинок Бездны",
        "description": "Оружие, закалённое кристаллической энергией.",
        "materials": {"scrap_metal": 2, "abyss_crystal": 3},
    },
    "guardian_armor": {
        "name": "Доспех стража",
        "description": "Тяжёлая броня, скреплённая осколками Бездны.",
        "materials": {"beast_hide": 2, "abyss_crystal": 3, "scrap_metal": 2},
    },
}


def build_crafting_catalog(items):
    counts = Counter(item for item in items if item in ITEMS)
    result = []
    for item_id, recipe in RECIPES.items():
        result.append({
            "id": item_id,
            "name": recipe["name"],
            "description": recipe["description"],
            "materials": [
                {"id": material, "name": ITEMS[material]["name"],
                 "required": amount, "owned": counts.get(material, 0)}
                for material, amount in recipe["materials"].items()
            ],
            "owned": counts.get(item_id, 0),
            "can_craft": counts.get(item_id, 0) == 0 and all(
                counts.get(material, 0) >= amount
                for material, amount in recipe["materials"].items()
            ),
            "stats": {
                "damage": ITEMS[item_id].get("damage", 0),
                "armor": ITEMS[item_id].get("armor", 0),
            },
        })
    return result


def craft_item(user_id, item_id):
    recipe = RECIPES.get(item_id)
    if not recipe:
        return {"ok": False, "error": "unknown_recipe"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
        player = db.execute("SELECT inventory FROM players WHERE id=?" + lock, (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        counts = Counter(inventory)
        if item_id in counts:
            db.rollback()
            return {"ok": False, "error": "already_owned"}
        missing = {
            material: amount - counts.get(material, 0)
            for material, amount in recipe["materials"].items()
            if counts.get(material, 0) < amount
        }
        if missing:
            db.rollback()
            return {"ok": False, "error": "materials_missing"}
        for material, amount in recipe["materials"].items():
            for _ in range(amount):
                inventory.remove(material)
        inventory.append(item_id)
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(inventory), user_id))
        db.commit()
        return {"ok": True, "item": ITEMS[item_id], "inventory": inventory}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
