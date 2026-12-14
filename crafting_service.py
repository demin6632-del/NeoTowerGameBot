"""Transactional crafting and equipment upgrades for the NEXUS forge."""
from collections import Counter
import hashlib
import json
import math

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
    "ash_maw_helm": {
        "name": "Шлем Пожирателя",
        "description": "Редкий элемент Пепельного комплекта.",
        "materials": {"iron_ore": 3, "trophy_ash_maw": 1, "arcane_dust": 2},
        "unlock_flag": "recipe_unlocked:ash_maw_helm",
    },
    "bone_king_robe": {
        "name": "Мантия Костяного короля",
        "description": "Редкий элемент Некромантского комплекта.",
        "materials": {"dark_wood": 3, "trophy_bone_king": 1, "soul_shard": 2},
        "unlock_flag": "recipe_unlocked:bone_king_robe",
    },
    "golemheart_shield": {
        "name": "Щит Сердца голема",
        "description": "Редкий элемент Каменного комплекта.",
        "materials": {"iron_ore": 4, "trophy_golem_heart": 1, "guardian_core": 1},
        "unlock_flag": "recipe_unlocked:golemheart_shield",
    },
    "mistwalker_boots": {
        "name": "Сапоги Туманного странника",
        "description": "Редкий элемент Туманного комплекта.",
        "materials": {"dark_wood": 3, "trophy_mist_horror": 1, "abyss_crystal": 3},
        "unlock_flag": "recipe_unlocked:mistwalker_boots",
    },
    "dragonheart_ring": {
        "name": "Кольцо Драконьего сердца",
        "description": "Легендарный элемент Драконьего комплекта.",
        "materials": {"trophy_ancient_dragon": 1, "soul_shard": 3, "abyss_crystal": 4},
        "unlock_flag": "recipe_unlocked:dragonheart_ring",
    },
}

AFFIXES = {
    "keen": {"name": "Меткий", "damage": 3, "armor": 0, "label": "⚔️ Меткий"},
    "sturdy": {"name": "Крепкий", "damage": 0, "armor": 3, "label": "🛡 Крепкий"},
}
ENCHANTMENTS = {
    "flame": {"name": "Пламенное", "damage": 4, "armor": 0,
              "materials": {"arcane_dust": 3, "soul_shard": 1}},
    "ward": {"name": "Защитное", "damage": 0, "armor": 4,
             "materials": {"arcane_dust": 2, "soul_shard": 2}},
}


def gear_affixes(flags):
    result = {}
    for flag in flags or []:
        if not isinstance(flag, str) or not flag.startswith("gear_affix:"):
            continue
        parts = flag.split(":")
        if len(parts) == 3 and parts[1] in ITEMS and parts[2] in AFFIXES:
            result[parts[1]] = parts[2]
    return result


def gear_enchantments(flags):
    result = {}
    for flag in flags or []:
        if not isinstance(flag, str) or not flag.startswith("gear_enchant:"):
            continue
        parts = flag.split(":")
        if len(parts) == 3 and parts[1] in ITEMS and parts[2] in ENCHANTMENTS:
            result[parts[1]] = parts[2]
    return result


def gear_stat_modifiers(flags):
    """Return additive combat stats for permanently modified equipment."""
    result = {}
    for item_id, affix_id in gear_affixes(flags).items():
        affix = AFFIXES[affix_id]
        result.setdefault(item_id, {"damage": 0, "armor": 0})
        result[item_id]["damage"] += affix["damage"]
        result[item_id]["armor"] += affix["armor"]
    for item_id, enchant_id in gear_enchantments(flags).items():
        enchant = ENCHANTMENTS[enchant_id]
        result.setdefault(item_id, {"damage": 0, "armor": 0})
        result[item_id]["damage"] += enchant["damage"]
        result[item_id]["armor"] += enchant["armor"]
    return result


def _crafted_affix(user_id, item_id):
    item = ITEMS[item_id]
    rarity = item.get("rarity", "common")
    if rarity == "common":
        return None
    stats = [key for key in ("damage", "armor") if item.get(key, 0)]
    if not stats:
        return None
    if len(stats) == 1:
        return "keen" if stats[0] == "damage" else "sturdy"
    digest = hashlib.sha256(f"{user_id}:{item_id}".encode("utf-8")).digest()
    return "keen" if digest[0] % 2 == 0 else "sturdy"


def build_enchantment_catalog(items, flags):
    counts = Counter(item for item in items if item in ITEMS)
    enchanted = gear_enchantments(flags)
    result = []
    for item_id, quantity in counts.items():
        item = ITEMS[item_id]
        if quantity < 1 or item.get("type") not in {
            "weapon", "armor", "helmet", "shield", "gloves", "boots",
            "ring", "amulet", "artifact"
        }:
            continue
        if item_id in enchanted:
            continue
        options = []
        if item.get("damage", 0):
            options.append("flame")
        if item.get("armor", 0):
            options.append("ward")
        if options:
            result.append({"id": item_id, "name": item["name"], "options": options})
    return result


def enchant_equipment(user_id, item_id, enchant_id):
    enchant = ENCHANTMENTS.get(enchant_id)
    if not enchant or item_id not in ITEMS:
        return {"ok": False, "error": "unknown_enchantment"}
    item = ITEMS[item_id]
    if item.get("type") not in {
        "weapon", "armor", "helmet", "shield", "gloves", "boots",
        "ring", "amulet", "artifact"
    }:
        return {"ok": False, "error": "unknown_equipment"}
    if (enchant["damage"] and not item.get("damage")) or (enchant["armor"] and not item.get("armor")):
        return {"ok": False, "error": "incompatible_enchantment"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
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
        if item_id in gear_enchantments(flags):
            db.rollback()
            return {"ok": False, "error": "already_enchanted"}
        player = db.execute("SELECT inventory FROM players WHERE id=?" + lock, (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        if item_id not in inventory:
            db.rollback()
            return {"ok": False, "error": "equipment_not_owned"}
        if not _remove_materials(inventory, enchant["materials"]):
            db.rollback()
            return {"ok": False, "error": "materials_missing"}
        flags.append(f"gear_enchant:{item_id}:{enchant_id}")
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(inventory), user_id))
        db.execute(
            "UPDATE story_progress SET flags=? WHERE user_id=?",
            (json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":")), user_id),
        )
        db.commit()
        return {"ok": True, "item": item_id, "enchantment": enchant_id, "inventory": inventory}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


MAX_UPGRADE_LEVEL = 5
UPGRADE_RECIPES = {
    1: {"scrap_metal": 2, "beast_hide": 1},
    2: {"scrap_metal": 2, "abyss_crystal": 2},
    3: {"abyss_crystal": 3, "beast_hide": 2},
    4: {"abyss_crystal": 5, "arcane_dust": 3, "guardian_trophy": 1},
    5: {"abyss_crystal": 8, "soul_shard": 5, "guardian_trophy": 2, "guardian_core": 1},
}

EQUIPMENT_TYPES = {"weapon", "armor", "helmet", "shield", "gloves", "boots", "ring", "amulet", "artifact"}


def max_gear_durability(item_id):
    rarity = ITEMS.get(item_id, {}).get("rarity", "common")
    return {"common": 100, "uncommon": 120, "rare": 140,
            "epic": 160, "legendary": 180}.get(rarity, 100)


def gear_durability(flags):
    result = {}
    for flag in flags or []:
        if not isinstance(flag, str) or not flag.startswith("gear_durability:"):
            continue
        parts = flag.split(":")
        if len(parts) != 4 or parts[1] not in ITEMS:
            continue
        try:
            maximum = max(1, min(int(parts[3]), 300))
            current = max(0, min(int(parts[2]), maximum))
        except (TypeError, ValueError):
            continue
        result[parts[1]] = {"current": current, "maximum": maximum}
    return result


def durability_for_item(item_id, flags):
    saved = gear_durability(flags).get(item_id)
    maximum = max_gear_durability(item_id)
    if not saved:
        return {"current": maximum, "maximum": maximum}
    return {"current": min(saved["current"], maximum), "maximum": maximum}


def build_durability_catalog(items, flags):
    counts = Counter(item for item in items if item in ITEMS)
    result = []
    for item_id, quantity in counts.items():
        if ITEMS[item_id].get("type") not in EQUIPMENT_TYPES:
            continue
        state = durability_for_item(item_id, flags)
        missing = state["maximum"] - state["current"]
        if missing <= 0:
            continue
        materials = {
            "scrap_metal": max(1, math.ceil(missing / 25)),
            "beast_hide": max(1, math.ceil(missing / 50)),
        }
        owned = Counter(items)
        result.append({
            "id": item_id, "name": ITEMS[item_id]["name"],
            "current": state["current"], "maximum": state["maximum"],
            "percent": int(state["current"] * 100 / state["maximum"]),
            "broken": state["current"] <= 0, "quantity": quantity,
            "materials": _material_rows(materials, owned),
            "can_repair": all(owned.get(key, 0) >= amount for key, amount in materials.items()),
        })
    return result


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
        player = db.execute("SELECT inventory FROM players WHERE id=?" + lock, (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        if item_id in inventory:
            db.rollback()
            return {"ok": False, "error": "already_owned"}
        if not _remove_materials(inventory, recipe["materials"]):
            db.rollback()
            return {"ok": False, "error": "materials_missing"}
        inventory.append(item_id)
        affix_id = _crafted_affix(user_id, item_id)
        if affix_id:
            flags.append(f"gear_affix:{item_id}:{affix_id}")
            db.execute(
                "UPDATE story_progress SET flags=? WHERE user_id=?",
                (json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":")), user_id),
            )
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(inventory), user_id))
        db.commit()
        return {"ok": True, "item": ITEMS[item_id], "inventory": inventory, "affix": affix_id}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()



def repair_equipment(user_id, item_id):
    if item_id not in ITEMS or ITEMS[item_id].get("type") not in EQUIPMENT_TYPES:
        return {"ok": False, "error": "unknown_equipment"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
        db.execute(
            "INSERT INTO story_progress(user_id, scene, flags, completed) "
            "VALUES(?,0,'[]',0) ON CONFLICT(user_id) DO NOTHING", (user_id,)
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
        player = db.execute(
            "SELECT inventory FROM players WHERE id=?" + lock, (user_id,)
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        if item_id not in inventory:
            db.rollback()
            return {"ok": False, "error": "equipment_not_owned"}
        state = durability_for_item(item_id, flags)
        missing = state["maximum"] - state["current"]
        if missing <= 0:
            db.rollback()
            return {"ok": False, "error": "already_repaired"}
        materials = {
            "scrap_metal": max(1, math.ceil(missing / 25)),
            "beast_hide": max(1, math.ceil(missing / 50)),
        }
        if not _remove_materials(inventory, materials):
            db.rollback()
            return {"ok": False, "error": "materials_missing"}
        prefix = "gear_durability:" + item_id + ":"
        flags = [value for value in flags if not (
            isinstance(value, str) and value.startswith(prefix)
        )]
        flags.append(f"gear_durability:{item_id}:{state['maximum']}:{state['maximum']}")
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(inventory), user_id))
        db.execute(
            "UPDATE story_progress SET flags=? WHERE user_id=?",
            (json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":")), user_id),
        )
        db.commit()
        return {"ok": True, "item": item_id, "durability": state["maximum"],
                "inventory": inventory, "materials": materials}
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
        player = db.execute("SELECT inventory FROM players WHERE id=?" + lock, (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        if item_id not in inventory:
            db.rollback()
            return {"ok": False, "error": "equipment_not_owned"}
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
