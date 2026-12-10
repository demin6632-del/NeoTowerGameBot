"""Class-specific skill trees with persistent, one-time passive upgrades."""
import json

from database import connect, get_player, get_story_progress


SKILL_TREES = {
    "cyborg": {
        "class_name": "Рыцарь",
        "skills": [
            {"id": "knight_guard", "name": "Стальная стойка", "level": 2, "description": "Укрепляет броню.", "armor": 4, "hp": 0, "damage": 0},
            {"id": "knight_heart", "name": "Сердце бастиона", "level": 4, "description": "Увеличивает запас здоровья.", "armor": 0, "hp": 25, "damage": 0},
            {"id": "knight_crush", "name": "Сокрушительный удар", "level": 6, "description": "Усиливает физическую атаку.", "armor": 0, "hp": 0, "damage": 5},
        ],
    },
    "ninja": {
        "class_name": "Ассасин",
        "skills": [
            {"id": "assassin_precision", "name": "Смертельная точность", "level": 2, "description": "Повышает урон быстрых атак.", "armor": 0, "hp": 0, "damage": 5},
            {"id": "assassin_shadow", "name": "Теневая поступь", "level": 4, "description": "Укрепляет защиту и выживаемость.", "armor": 2, "hp": 20, "damage": 0},
            {"id": "assassin_execution", "name": "Искусство казни", "level": 6, "description": "Значительно усиливает атаку.", "armor": 0, "hp": 0, "damage": 6},
        ],
    },
    "psionic": {
        "class_name": "Маг",
        "skills": [
            {"id": "mage_focus", "name": "Фокус Бездны", "level": 2, "description": "Усиливает магический урон.", "armor": 0, "hp": 0, "damage": 5},
            {"id": "mage_ward", "name": "Рунный барьер", "level": 4, "description": "Создаёт дополнительную защиту.", "armor": 3, "hp": 0, "damage": 0},
            {"id": "mage_vitality", "name": "Живой источник", "level": 6, "description": "Увеличивает жизненную силу.", "armor": 0, "hp": 25, "damage": 0},
        ],
    },
}


def build_skill_tree(player, progress):
    player = dict(player)
    tree = SKILL_TREES.get(player.get("hero"), SKILL_TREES["cyborg"])
    flags = set(progress.get("flags", []))
    learned = [skill for skill in tree["skills"] if "skill:" + skill["id"] in flags]
    points_total = max(0, int(player.get("level", 1)) // 2)
    points_available = max(0, points_total - len(learned))
    previous_learned = True
    skills = []
    for skill in tree["skills"]:
        is_learned = "skill:" + skill["id"] in flags
        unlocked = int(player.get("level", 1)) >= skill["level"] and previous_learned
        skills.append({
            **skill,
            "learned": is_learned,
            "unlocked": unlocked,
            "can_learn": unlocked and not is_learned and points_available > 0,
            "status": "learned" if is_learned else "available" if unlocked and points_available > 0 else "locked",
        })
        previous_learned = is_learned
    return {
        "class_name": tree["class_name"],
        "level": int(player.get("level", 1)),
        "points_total": points_total,
        "points_spent": len(learned),
        "points_available": points_available,
        "skills": skills,
    }


def learn_skill(user_id, skill_id):
    """Atomically spend one earned skill point and apply its passive stats once."""
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
        player = db.execute("SELECT * FROM players WHERE id=?" + lock, (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        tree = SKILL_TREES.get(player["hero"])
        if not tree:
            db.rollback()
            return {"ok": False, "error": "unknown_class"}
        skill = next((entry for entry in tree["skills"] if entry["id"] == skill_id), None)
        if not skill:
            db.rollback()
            return {"ok": False, "error": "unknown_skill"}
        db.execute(
            "INSERT INTO story_progress(user_id, scene, flags, completed) VALUES(?,0,'[]',0) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        progress = db.execute("SELECT flags FROM story_progress WHERE user_id=?" + lock, (user_id,)).fetchone()
        try:
            flags = json.loads(progress["flags"] or "[]")
        except (TypeError, ValueError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        marker = "skill:" + skill_id
        if marker in flags:
            db.rollback()
            return {"ok": False, "error": "skill_already_learned"}
        tree_state = build_skill_tree(player, {"flags": flags})
        if int(player["level"]) < int(skill["level"]):
            db.rollback()
            return {"ok": False, "error": "level_too_low"}
        if not tree_state["points_available"]:
            db.rollback()
            return {"ok": False, "error": "no_skill_points"}
        index = next(i for i, entry in enumerate(tree["skills"]) if entry["id"] == skill_id)
        if index and ("skill:" + tree["skills"][index - 1]["id"]) not in flags:
            db.rollback()
            return {"ok": False, "error": "skill_prerequisite"}
        flags.append(marker)
        db.execute(
            "UPDATE players SET hp=hp+?, damage=damage+?, armor=armor+? WHERE id=?",
            (skill["hp"], skill["damage"], skill["armor"], user_id),
        )
        db.execute("UPDATE story_progress SET flags=? WHERE user_id=?",
                   (json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":")), user_id))
        db.commit()
        return {"ok": True, "skill": skill, "tree": build_skill_tree(get_player(user_id), get_story_progress(user_id))}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
