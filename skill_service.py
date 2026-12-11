"""Class-specific skill trees with permanent specializations and passive upgrades."""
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
        "specializations": [
            {"id": "vanguard", "name": "Авангард", "description": "Несокрушимый защитник передовой.", "skills": [
                {"id": "knight_vanguard", "name": "Несокрушимый бастион", "level": 8, "description": "Укрепляет стойкость и запас здоровья. Особый навык снижает ответный урон на 25%.", "armor": 5, "hp": 20, "damage": 0},
                {"id": "knight_last_stand", "name": "Последний рубеж", "level": 10, "description": "Закаляет тело. После особого навыка ответный урон снижается на 40%.", "armor": 5, "hp": 30, "damage": 0},
            ]},
            {"id": "juggernaut", "name": "Разрушитель", "description": "Тяжёлый боец, сокрушающий врагов.", "skills": [
                {"id": "knight_juggernaut", "name": "Таран Бездны", "level": 8, "description": "Значительно усиливает атаку. Особый навык наносит на 25% больше урона.", "armor": 0, "hp": 0, "damage": 8},
                {"id": "knight_annihilation", "name": "Абсолютное сокрушение", "level": 10, "description": "Превращает силу в разрушительный урон: ещё +15% к особой атаке.", "armor": 0, "hp": 10, "damage": 10},
            ]},
        ],
    },
    "ninja": {
        "class_name": "Ассасин",
        "skills": [
            {"id": "assassin_precision", "name": "Смертельная точность", "level": 2, "description": "Повышает урон быстрых атак.", "armor": 0, "hp": 0, "damage": 5},
            {"id": "assassin_shadow", "name": "Теневая поступь", "level": 4, "description": "Укрепляет защиту и выживаемость.", "armor": 2, "hp": 20, "damage": 0},
            {"id": "assassin_execution", "name": "Искусство казни", "level": 6, "description": "Значительно усиливает атаку.", "armor": 0, "hp": 0, "damage": 6},
        ],
        "specializations": [
            {"id": "phantom", "name": "Фантом", "description": "Скорость, уклонение и точные удары.", "skills": [
                {"id": "assassin_phantom", "name": "Шаг сквозь тень", "level": 8, "description": "Повышает защиту и шанс критического особого удара до 40%.", "armor": 3, "hp": 0, "damage": 5},
                {"id": "assassin_afterimage", "name": "Призрачный след", "level": 10, "description": "Совершенствует технику: шанс критического особого удара достигает 50%.", "armor": 2, "hp": 10, "damage": 7},
            ]},
            {"id": "executioner", "name": "Палач", "description": "Максимальный урон по опасным целям.", "skills": [
                {"id": "assassin_executioner", "name": "Метка палача", "level": 8, "description": "Усиливает особую атаку на 30%.", "armor": 0, "hp": 0, "damage": 9},
                {"id": "assassin_final_cut", "name": "Последний разрез", "level": 10, "description": "Увеличивает запас здоровья и добавляет ещё 15% урона особой атаке.", "armor": 0, "hp": 15, "damage": 9},
            ]},
        ],
    },
    "psionic": {
        "class_name": "Маг",
        "skills": [
            {"id": "mage_focus", "name": "Фокус Бездны", "level": 2, "description": "Усиливает магический урон.", "armor": 0, "hp": 0, "damage": 5},
            {"id": "mage_ward", "name": "Рунный барьер", "level": 4, "description": "Создаёт дополнительную защиту.", "armor": 3, "hp": 0, "damage": 0},
            {"id": "mage_vitality", "name": "Живой источник", "level": 6, "description": "Увеличивает жизненную силу.", "armor": 0, "hp": 25, "damage": 0},
        ],
        "specializations": [
            {"id": "arcanist", "name": "Арканист", "description": "Мастер разрушительной энергии Бездны.", "skills": [
                {"id": "mage_arcanist", "name": "Сфера распада", "level": 8, "description": "Усиливает особую атаку Арканиста на 25%.", "armor": 0, "hp": 0, "damage": 9},
                {"id": "mage_cataclysm", "name": "Катаклизм", "level": 10, "description": "Увеличивает силу и жизненный резерв: ещё +15% к особой атаке.", "armor": 0, "hp": 15, "damage": 10},
            ]},
            {"id": "warden", "name": "Хранитель рун", "description": "Защитная магия и устойчивость.", "skills": [
                {"id": "mage_warden", "name": "Печать хранителя", "level": 8, "description": "Укрепляет барьер: особый навык лечит на 25 HP и снижает ответный урон на 25%.", "armor": 5, "hp": 15, "damage": 0},
                {"id": "mage_aegis", "name": "Эгида Бездны", "level": 10, "description": "Усиливает барьер: особый навык лечит на 35 HP и снижает ответный урон на 40%.", "armor": 6, "hp": 25, "damage": 0},
            ]},
        ],
    },
}


def _skill_status(skill, learned, can_learn):
    return "learned" if learned else "available" if can_learn else "locked"


def build_skill_tree(player, progress):
    player = dict(player)
    tree = SKILL_TREES.get(player.get("hero"), SKILL_TREES["cyborg"])
    flags = set(progress.get("flags", []))
    chosen = next((spec for spec in tree["specializations"]
                   if "specialization:" + spec["id"] in flags), None)
    learned_count = sum(1 for skill in tree["skills"] if "skill:" + skill["id"] in flags)
    if chosen:
        learned_count += sum(1 for skill in chosen["skills"] if "skill:" + skill["id"] in flags)
    points_total = max(0, int(player.get("level", 1)) // 2)
    points_available = max(0, points_total - learned_count)
    core_complete = all("skill:" + skill["id"] in flags for skill in tree["skills"])
    skills = []
    for index, skill in enumerate(tree["skills"]):
        learned = "skill:" + skill["id"] in flags
        prerequisite = index == 0 or "skill:" + tree["skills"][index - 1]["id"] in flags
        can_learn = (not learned and prerequisite and int(player.get("level", 1)) >= skill["level"]
                     and points_available > 0)
        skills.append({**skill, "branch": "core", "learned": learned,
                       "can_learn": can_learn, "status": _skill_status(skill, learned, can_learn)})

    for spec in tree["specializations"]:
        for index, skill in enumerate(spec["skills"]):
            learned = "skill:" + skill["id"] in flags
            spec_selected = chosen and chosen["id"] == spec["id"]
            prerequisite = core_complete if index == 0 else (
                bool(spec_selected) and "skill:" + spec["skills"][index - 1]["id"] in flags
            )
            branch_available = (chosen is None and index == 0) or bool(spec_selected)
            can_learn = (not learned and prerequisite and branch_available
                         and int(player.get("level", 1)) >= skill["level"] and points_available > 0)
            skills.append({**skill, "branch": spec["id"], "specialization_name": spec["name"],
                           "learned": learned, "can_learn": can_learn,
                           "status": _skill_status(skill, learned, can_learn)})

    return {
        "class_name": tree["class_name"],
        "level": int(player.get("level", 1)),
        "points_total": points_total,
        "points_spent": learned_count,
        "points_available": points_available,
        "core_complete": core_complete,
        "chosen_specialization": chosen["id"] if chosen else None,
        "specializations": [{"id": spec["id"], "name": spec["name"],
                             "description": spec["description"],
                             "selected": bool(chosen and chosen["id"] == spec["id"])}
                            for spec in tree["specializations"]],
        "skills": skills,
    }


def learn_skill(user_id, skill_id):
    """Atomically spend one earned skill point and permanently select a specialization."""
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
        player = db.execute("SELECT * FROM players WHERE id=?" + lock, (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        # Keep legacy/unknown hero records usable with the established default tree.
        tree = SKILL_TREES.get(player["hero"], SKILL_TREES["cyborg"])
        all_skills = list(tree["skills"])
        spec_by_skill = {}
        for spec in tree["specializations"]:
            for index, skill in enumerate(spec["skills"]):
                all_skills.append(skill)
                spec_by_skill[skill["id"]] = (spec, index)
        skill = next((entry for entry in all_skills if entry["id"] == skill_id), None)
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
        state = build_skill_tree(player, {"flags": flags})
        if not state["points_available"]:
            db.rollback()
            return {"ok": False, "error": "no_skill_points"}
        if int(player["level"]) < int(skill["level"]):
            db.rollback()
            return {"ok": False, "error": "level_too_low"}

        specialization = spec_by_skill.get(skill_id)
        if skill_id in {entry["id"] for entry in tree["skills"]}:
            index = next(i for i, entry in enumerate(tree["skills"]) if entry["id"] == skill_id)
            if index and "skill:" + tree["skills"][index - 1]["id"] not in flags:
                db.rollback()
                return {"ok": False, "error": "skill_prerequisite"}
        elif specialization:
            spec, index = specialization
            selected = next((entry for entry in tree["specializations"]
                             if "specialization:" + entry["id"] in flags), None)
            if selected and selected["id"] != spec["id"]:
                db.rollback()
                return {"ok": False, "error": "specialization_locked"}
            if not all("skill:" + entry["id"] in flags for entry in tree["skills"]):
                db.rollback()
                return {"ok": False, "error": "skill_prerequisite"}
            if index and "skill:" + spec["skills"][index - 1]["id"] not in flags:
                db.rollback()
                return {"ok": False, "error": "skill_prerequisite"}
            if not selected:
                if index:
                    db.rollback()
                    return {"ok": False, "error": "skill_prerequisite"}
                flags.append("specialization:" + spec["id"])
        else:
            db.rollback()
            return {"ok": False, "error": "unknown_skill"}

        flags.append(marker)
        # Match level-up behavior: a permanent max-HP increase also raises
        # current HP by the same amount, without exceeding the new maximum.
        new_max_hp = int(player["hp"]) + int(skill["hp"])
        new_current_hp = min(
            new_max_hp,
            max(0, int(player["current_hp"] or 0)) + int(skill["hp"]),
        )
        db.execute(
            "UPDATE players SET hp=?, current_hp=?, damage=damage+?, armor=armor+? WHERE id=?",
            (new_max_hp, new_current_hp, skill["damage"], skill["armor"], user_id),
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
