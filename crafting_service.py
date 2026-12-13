"""Transactional crafting and equipment upgrades for the NEXUS forge."""
from collections import Counter
import json

from database import connect, get_story_progress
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
    "hunter_blade": {"name": "Клинок охотника", "description": "Лёгкое оружие следопытов для быстрых ударов.", "materials": {"iron_ore": 2, "monster_fang": 2, "beast_hide": 1}},
    "runic_saber": {"name": "Руническая сабля", "description": "Сабля с рунами, усиливающими режущую кромку.", "materials": {"iron_ore": 3, "arcane_dust": 2, "abyss_crystal": 1}},
    "storm_halberd": {"name": "Алебарда бури", "description": "Тяжёлое оружие, пропитанное энергией грозы.", "materials": {"iron_ore": 4, "dark_wood": 2, "arcane_dust": 2, "abyss_crystal": 2}},
    "dragon_fang": {"name": "Клык дракона", "description": "Редкий клинок из трофеев древнего чудовища.", "materials": {"monster_fang": 3, "dark_wood": 2, "soul_shard": 2, "abyss_crystal": 3}, "unlock_flag": "recipe_unlocked:dragon_fang"},
    "void_reaper": {"name": "Жнец Пустоты", "description": "Легендарное оружие из чистой энергии Бездны.", "materials": {"dark_wood": 4, "arcane_dust": 4, "soul_shard": 5, "guardian_core": 1, "abyss_crystal": 6}, "unlock_flag": "recipe_unlocked:void_reaper"},
    "scout_armor": {"name": "Доспех разведчика", "description": "Подвижная броня для долгих вылазок.", "materials": {"iron_ore": 2, "dark_wood": 2, "beast_hide": 2}},
    "rune_plate": {"name": "Рунический панцирь", "description": "Панцирь с защитными рунами.", "materials": {"iron_ore": 3, "dark_wood": 2, "arcane_dust": 2, "abyss_crystal": 1}},
    "storm_guard": {"name": "Броня грозового стража", "description": "Тяжёлая броня, закалённая энергией бури.", "materials": {"iron_ore": 4, "dark_wood": 3, "guardian_core": 1, "abyss_crystal": 2}},
    "dragon_scale": {"name": "Чешуйчатый доспех", "description": "Прочный комплект из чешуи древнего дракона.", "materials": {"dark_wood": 4, "monster_fang": 3, "guardian_core": 1, "abyss_crystal": 4}},
    "void_aegis": {"name": "Эгида Пустоты", "description": "Легендарный панцирь, выдерживающий удары Бездны.", "materials": {"dark_wood": 5, "arcane_dust": 5, "soul_shard": 4, "guardian_core": 2, "abyss_crystal": 7}, "unlock_flag": "recipe_unlocked:void_aegis"},
    "iron_helm": {"name": "Железный шлем", "description": "Простой шлем для защиты головы.", "materials": {"scrap_metal": 3}},
    "abyss_helm": {"name": "Шлем Бездны", "description": "Шлем, закалённый энергией Бездны.", "materials": {"iron_ore": 3, "arcane_dust": 3, "abyss_crystal": 3}},
    "tower_shield": {"name": "Башенный щит", "description": "Надёжный щит защитников башни.", "materials": {"iron_ore": 3, "dark_wood": 1, "beast_hide": 1}},
    "guardian_shield": {"name": "Щит стража", "description": "Тяжёлый щит древнего стража.", "materials": {"iron_ore": 4, "arcane_dust": 2, "guardian_core": 1, "guardian_trophy": 1, "abyss_crystal": 3}, "unlock_flag": "recipe_unlocked:guardian_shield"},
    "scout_gloves": {"name": "Перчатки разведчика", "description": "Улучшают хват и точность ударов.", "materials": {"dark_wood": 2, "monster_fang": 1, "beast_hide": 2}},
    "titan_gauntlets": {"name": "Рукавицы титана", "description": "Мощные рукавицы с усиленными пластинами.", "materials": {"iron_ore": 4, "dark_wood": 2, "guardian_core": 1, "guardian_trophy": 1, "abyss_crystal": 2}, "unlock_flag": "recipe_unlocked:titan_gauntlets"},
    "swift_boots": {"name": "Сапоги странника", "description": "Лёгкая обувь для дальних походов.", "materials": {"dark_wood": 2, "beast_hide": 3}},
    "void_boots": {"name": "Сапоги Пустоты", "description": "Обувь, наполненная энергией разлома.", "materials": {"dark_wood": 3, "soul_shard": 2, "abyss_crystal": 4}},
    "warrior_ring": {"name": "Кольцо бойца", "description": "Простое кольцо, усиливающее атаки.", "materials": {"iron_ore": 1, "arcane_dust": 1, "abyss_crystal": 1}},
    "abyss_ring": {"name": "Кольцо Бездны", "description": "Легендарное кольцо с двойным усилением.", "materials": {"arcane_dust": 3, "soul_shard": 3, "abyss_crystal": 5}},
    "old_amulet": {"name": "Древний амулет", "description": "Амулет с защитными рунами.", "materials": {"dark_wood": 1, "soul_shard": 1, "abyss_crystal": 2}},
    "heart_amulet": {"name": "Амулет живого сердца", "description": "Мощный талисман защиты.", "materials": {"dark_wood": 2, "soul_shard": 2, "abyss_crystal": 3}},
    "abyss_artifact": {"name": "Артефакт Бездны", "description": "Реликвия, усиливающая и атаку, и защиту.", "materials": {"arcane_dust": 4, "soul_shard": 4, "guardian_core": 1, "abyss_crystal": 6}, "unlock_flag": "recipe_unlocked:abyss_artifact"},
    "guardian_armor": {
        "name": "Доспех стража",
        "description": "Тяжёлая броня, скреплённая осколками Бездны.",
        "materials": {"dark_wood": 2, "monster_fang": 1, "guardian_core": 1, "guardian_trophy": 1, "abyss_crystal": 2},
        "unlock_flag": "recipe_unlocked:guardian_armor",
    },
}

MAX_UPGRADE_LEVEL = 3
UPGRADE_RECIPES = {
    1: {"scrap_metal": 2, "beast_hide": 1},
    2: {"scrap_metal": 2, "abyss_crystal": 2},
    3: {"abyss_crystal": 3, "beast_hide": 2},
}


def equipment_upgrade_levels(flags):
    levels = {}
    for flag in flags or []:
        if not isinstance(flag, str) or not flag.startswith("equipment_upgrade:"):
            continue
        parts = flag.split(":")
        if len(parts) != 3 or parts[1] not in ITEMS:
            continue
        try:
            level = int(parts[2])
        except ValueError:
            continue
        if 1 <= level <= MAX_UPGRADE_LEVEL:
            levels[parts[1]] = max(levels.get(parts[1], 0), level)
    return levels


def get_equipment_upgrade_level(user_id, item_id):
    return equipment_upgrade_levels(get_story_progress(user_id)["flags"]).get(item_id, 0)


def _material_rows(materials, counts):
    return [
        {"id": material, "name": ITEMS[material]["name"], "required": amount,
         "owned": counts.get(material, 0)}
        for material, amount in materials.items()
    ]


def build_crafting_catalog(items, flags=None):
    counts = Counter(item for item in items if item in ITEMS)
    unlocked_flags = set(flag for flag in (flags or []) if isinstance(flag, str))
    result = []
    for item_id, recipe in RECIPES.items():
        result.append({
            "id": item_id,
            "name": recipe["name"],
            "description": recipe["description"],
            "materials": _material_rows(recipe["materials"], counts),
            "owned": counts.get(item_id, 0),
            "locked": bool(recipe.get("unlock_flag") and recipe["unlock_flag"] not in unlocked_flags),
            "can_craft": (not recipe.get("unlock_flag") or recipe["unlock_flag"] in unlocked_flags)
            and counts.get(item_id, 0) == 0 and all(
                counts.get(material, 0) >= amount
                for material, amount in recipe["materials"].items()
            ),
            "stats": {
                "damage": ITEMS[item_id].get("damage", 0),
                "armor": ITEMS[item_id].get("armor", 0),
            },
        })
    return result


def build_upgrade_catalog(items, flags):
    counts = Counter(item for item in items if item in ITEMS)
    levels = equipment_upgrade_levels(flags)
    result = []
    for item_id, quantity in counts.items():
        item = ITEMS[item_id]
        if item.get("type") not in {"weapon", "armor", "helmet", "shield", "gloves", "boots", "ring", "amulet", "artifact"}:
            continue
        level = levels.get(item_id, 0)
        next_level = level + 1
        materials = UPGRADE_RECIPES.get(next_level, {})
        result.append({
            "id": item_id,
            "name": item["name"],
            "type": item["type"],
            "quantity": quantity,
            "level": level,
            "next_level": next_level if next_level <= MAX_UPGRADE_LEVEL else None,
            "current_stat": item.get("damage", item.get("armor", 0)) + level * 3,
            "stat_name": "Урон и защита" if item.get("damage") and item.get("armor") else ("Урон" if item.get("damage") else "Защита"),
            "current_stats": {
                "damage": item.get("damage", 0) + (level * 3 if item.get("damage") else 0),
                "armor": item.get("armor", 0) + (level * 3 if item.get("armor") else 0),
            },
            "next_stats": {
                "damage": item.get("damage", 0) + (next_level * 3 if item.get("damage") else 0),
                "armor": item.get("armor", 0) + (next_level * 3 if item.get("armor") else 0),
            } if next_level <= MAX_UPGRADE_LEVEL else None,
            "next_stat": item.get("damage", item.get("armor", 0)) + next_level * 3
                          if next_level <= MAX_UPGRADE_LEVEL else None,
            "materials": _material_rows(materials, counts),
            "maxed": level >= MAX_UPGRADE_LEVEL,
            "can_upgrade": level < MAX_UPGRADE_LEVEL and all(
                counts.get(material, 0) >= amount for material, amount in materials.items()
            ),
        })
    return result


def _remove_materials(inventory, materials):
    for material, amount in materials.items():
        if inventory.count(material) < amount:
            return False
    for material, amount in materials.items():
        for _ in range(amount):
            inventory.remove(material)
    return True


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
        db.execute(
            "INSERT INTO story_progress(user_id, scene, flags, completed) VALUES(?,0,'[]',0) "
            "ON CONFLICT(user_id) DO NOTHING", (user_id,)
        )
        progress = db.execute(
            "SELECT flags FROM story_progress WHERE user_id=?" + lock, (user_id,)
        ).fetchone()
        try:
            flags = json.loads(progress["flags"] or "[]") if progress else []
        except (TypeError, ValueError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        required_flag = recipe.get("unlock_flag")
        if required_flag and required_flag not in flags:
            db.rollback()
            return {"ok": False, "error": "recipe_locked"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        if item_id in inventory:
            db.rollback()
            return {"ok": False, "error": "already_owned"}
        if not _remove_materials(inventory, recipe["materials"]):
            db.rollback()
            return {"ok": False, "error": "materials_missing"}
        inventory.append(item_id)
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(inventory), user_id))
        db.commit()
        return {"ok": True, "item": ITEMS[item_id], "inventory": inventory}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def upgrade_equipment(user_id, item_id):
    if item_id not in ITEMS or ITEMS[item_id].get("type") not in {"weapon", "armor", "helmet", "shield", "gloves", "boots", "ring", "amulet", "artifact"}:
        return {"ok": False, "error": "unknown_equipment"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
        player = db.execute("SELECT inventory FROM players WHERE id=?" + lock, (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        if item_id not in inventory:
            db.rollback()
            return {"ok": False, "error": "equipment_not_owned"}

        db.execute(
            "INSERT INTO story_progress(user_id, scene, flags, completed) VALUES(?,0,'[]',0) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        progress = db.execute("SELECT scene, flags, completed FROM story_progress WHERE user_id=?" + lock,
                               (user_id,)).fetchone()
        try:
            flags = json.loads(progress["flags"] or "[]")
        except (TypeError, ValueError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        level = equipment_upgrade_levels(flags).get(item_id, 0)
        if level >= MAX_UPGRADE_LEVEL:
            db.rollback()
            return {"ok": False, "error": "upgrade_max_level"}
        next_level = level + 1
        materials = UPGRADE_RECIPES[next_level]
        if not _remove_materials(inventory, materials):
            db.rollback()
            return {"ok": False, "error": "materials_missing"}
        flags = [flag for flag in flags if not (
            isinstance(flag, str) and flag.startswith("equipment_upgrade:" + item_id + ":")
        )]
        flags.append(f"equipment_upgrade:{item_id}:{next_level}")
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(inventory), user_id))
        db.execute("UPDATE story_progress SET flags=? WHERE user_id=?",
                   (json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":")), user_id))
        db.commit()
        return {"ok": True, "item": item_id, "level": next_level, "inventory": inventory,
                "flags": flags}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
