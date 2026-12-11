"""Cooperative expeditions for independent player parties (not guild-bound)."""
import json
import time
import uuid

from database import connect
from inventory import ITEMS

DIFFICULTIES = {
    "normal": {"label": "Обычная", "hp": 1.0, "damage": 1.0, "credits": 180, "xp": 180},
    "hard": {"label": "Сложная", "hp": 1.45, "damage": 1.25, "credits": 300, "xp": 300},
    "nightmare": {"label": "Кошмар", "hp": 2.0, "damage": 1.6, "credits": 500, "xp": 500},
}
REGIONS = {
    "ashlands": "Пепельные пустоши",
    "sunken": "Затонувший город",
    "solar": "Солнечный некрополь",
    "frost": "Мёрзлая граница",
    "rift": "Разлом Бездны",
}
DUNGEON_BOSSES = {
    "ashlands": ["Страж Бездны", "Пепельный палач", "Сердце Разлома"],
    "sunken": ["Утопленный надзиратель", "Хозяин глубин", "Левиафан руин"],
    "solar": ["Солнечный жрец", "Погребальный голем", "Затмённый фараон"],
    "frost": ["Ледяной дозорный", "Морозный палач", "Сердце вечной стужи"],
    "rift": ["Разломанный страж", "Пожиратель эха", "Аватар Бездны"],
}


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


def _active_row(db, party_id, lock=False):
    return db.execute(
        "SELECT * FROM party_expeditions WHERE party_id=? AND status IN ('recruiting','active') "
        "ORDER BY updated_at DESC LIMIT 1" + (_lock_clause() if lock else ""),
        (party_id,),
    ).fetchone()


def _state(row):
    try:
        value = json.loads(row["state"] or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def party_expedition_overview(user_id):
    db = connect()
    try:
        membership = db.execute("SELECT party_id FROM party_members WHERE user_id=?", (user_id,)).fetchone()
        if not membership:
            return {"available": False, "expedition": None}
        party_id = membership["party_id"]
        row = _active_row(db, party_id)
        if not row:
            row = db.execute(
                "SELECT * FROM party_expeditions WHERE party_id=? ORDER BY updated_at DESC LIMIT 1",
                (party_id,),
            ).fetchone()
        if not row:
            return {"available": True, "expedition": None}
        participants = [int(value) for value in json.loads(row["participants"] or "[]")]
        players = {}
        if participants:
            marks = ",".join("?" for _ in participants)
            players = {int(p["id"]): p for p in db.execute(
                f"SELECT id,name,hero,level,damage FROM players WHERE id IN ({marks})", tuple(participants)
            ).fetchall()}
        state = _state(row)
        turn = int(state.get("turn", 0)) % len(participants) if participants else 0
        stages = ["Маршрут", "Древняя ловушка", "Страж Бездны", "Пепельный палач", "Сердце Разлома"]
        return {"available": True, "expedition": {
            "id": row["expedition_id"], "status": row["status"], "stage": int(row["stage"]),
            "stage_name": ("Сбор отряда" if row["status"] == "recruiting" else
                           "Завершена" if row["status"] == "completed" else
                           "Отряд отступил" if row["status"] == "retreated" else
                           "Отряд пал" if row["status"] == "defeated" else
                           "Сбор отменён" if row["status"] == "cancelled" else (state.get("enemy_name") or stages[min(4, int(row["stage"]))])),
            "participants": [{"id": uid, "name": (players[uid]["name"] or "Путник") if uid in players else "Путник",
                              "hero": (players[uid]["hero"] or "cyborg") if uid in players else "cyborg",
                              "role": {"cyborg": "Страж", "ninja": "Штурмовик", "psionic": "Хранитель"} .get(players[uid]["hero"] if uid in players else "cyborg", "Страж"),
                              "role_bonus": {"cyborg": "−20% урона от босса отряду", "ninja": "+15% урона", "psionic": "Командное лечение один раз"} .get(players[uid]["hero"] if uid in players else "cyborg", "−20% урона от босса отряду"),
                              "level": int(players[uid]["level"] or 1) if uid in players else 1} for uid in participants],
            "is_leader": int(db.execute("SELECT leader_id FROM player_parties WHERE party_id=?", (party_id,)).fetchone()["leader_id"]) == int(user_id),
            "is_participant": int(user_id) in participants,
            "is_my_turn": bool(participants and participants[turn] == int(user_id)),
            "turn_name": ((players[participants[turn]]["name"] or "Путник") if participants[turn] in players else "Путник") if participants else "—",
            "enemy_hp": int(row["enemy_hp"]), "max_hp": int(row["max_hp"]),
            "enemy_name": state.get("enemy_name", "Страж Бездны"),
            "boss_number": max(0, int(row["stage"]) - 1), "boss_total": 3,
            "boss_phase": state.get("boss_phase", "Первая фаза"),
            "difficulty": row["difficulty"], "difficulty_label": DIFFICULTIES[row["difficulty"]]["label"],
            "region": row["region"], "region_name": REGIONS[row["region"]],
            "team_hp": int(state.get("team_hp", 0)), "team_max_hp": int(state.get("team_max_hp", 0)),
            "round": int(state.get("round", 0)),
            "votes": {"safe": sum(v == "safe" for v in state.get("route_votes", {}).values()),
                      "dangerous": sum(v == "dangerous" for v in state.get("route_votes", {}).values()),
                      "disarm": sum(v == "disarm" for v in state.get("hazard_votes", {}).values()),
                      "rush": sum(v == "rush" for v in state.get("hazard_votes", {}).values()),
                      "cast": len(state.get("route_votes", {})) if int(row["stage"]) == 0 else len(state.get("hazard_votes", {})),
                      "required": len(participants)},
            "reward_credits": int(state.get("reward_credits", 0)),
            "reward_xp": int(state.get("reward_xp", 0)),
            "support_used": [int(value) for value in state.get("support_used", [])],
            "can_support": bool(row["status"] == "active" and int(row["stage"]) >= 2 and int(user_id) in participants and int(user_id) not in {int(value) for value in state.get("support_used", [])} and any(int(p["id"]) == int(user_id) and p["hero"] == "psionic" for p in players.values())),
        }}
    finally:
        db.close()


def party_expedition_action(user_id, action, choice=None, difficulty="normal", region="ashlands"):
    allowed = {"start", "join", "depart", "route", "hazard", "attack", "support", "retreat", "cancel"}
    if action not in allowed:
        return {"ok": False, "error": "invalid_expedition_action"}
    if action == "route" and choice not in {"safe", "dangerous"}:
        return {"ok": False, "error": "invalid_expedition_choice"}
    if action == "hazard" and choice not in {"disarm", "rush"}:
        return {"ok": False, "error": "invalid_expedition_choice"}
    if action == "start" and (difficulty not in DIFFICULTIES or region not in REGIONS):
        return {"ok": False, "error": "invalid_expedition_settings"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        membership = db.execute("SELECT party_id,role FROM party_members WHERE user_id=?" + _lock_clause(), (user_id,)).fetchone()
        if not membership:
            db.rollback()
            return {"ok": False, "error": "not_in_party"}
        party_id = membership["party_id"]
        party = db.execute("SELECT leader_id FROM player_parties WHERE party_id=?" + _lock_clause(), (party_id,)).fetchone()
        row = _active_row(db, party_id, lock=True)
        now = int(time.time())
        if action == "start":
            if int(party["leader_id"]) != int(user_id):
                db.rollback()
                return {"ok": False, "error": "party_leader_only"}
            if row:
                db.rollback()
                return {"ok": False, "error": "expedition_exists"}
            expedition_id = uuid.uuid4().hex
            db.execute(
                "INSERT INTO party_expeditions(expedition_id,party_id,status,stage,participants,state,enemy_hp,max_hp,difficulty,region,updated_at,completed_at) "
                "VALUES(?,?,'recruiting',0,?,'{}',0,0,?,?,?,NULL)",
                (expedition_id, party_id, json.dumps([int(user_id)]), difficulty, region, now),
            )
            db.commit()
            return {"ok": True, "outcome": "recruiting", "expedition_id": expedition_id}
        if not row:
            db.rollback()
            return {"ok": False, "error": "expedition_not_found"}
        participants = [int(value) for value in json.loads(row["participants"] or "[]")]
        if action == "join":
            if row["status"] != "recruiting":
                db.rollback()
                return {"ok": False, "error": "expedition_not_recruiting"}
            if int(user_id) in participants:
                db.rollback()
                return {"ok": False, "error": "already_in_expedition"}
            if len(participants) >= 4:
                db.rollback()
                return {"ok": False, "error": "expedition_party_full"}
            participants.append(int(user_id))
            db.execute("UPDATE party_expeditions SET participants=?,updated_at=? WHERE expedition_id=?",
                       (json.dumps(participants), now, row["expedition_id"]))
            db.commit()
            return {"ok": True, "outcome": "joined", "participants": len(participants)}
        if int(user_id) not in participants:
            db.rollback()
            return {"ok": False, "error": "not_expedition_member"}
        state = _state(row)
        if action == "cancel":
            if row["status"] != "recruiting":
                db.rollback()
                return {"ok": False, "error": "expedition_not_recruiting"}
            if int(party["leader_id"]) != int(user_id):
                db.rollback()
                return {"ok": False, "error": "party_leader_only"}
            db.execute("UPDATE party_expeditions SET status='cancelled',updated_at=?,completed_at=? WHERE expedition_id=? AND status='recruiting'",
                       (now, now, row["expedition_id"]))
            db.commit()
            return {"ok": True, "outcome": "cancelled"}
        if action == "depart":
            if row["status"] != "recruiting":
                db.rollback()
                return {"ok": False, "error": "expedition_not_recruiting"}
            if int(party["leader_id"]) != int(user_id):
                db.rollback()
                return {"ok": False, "error": "party_leader_only"}
            if len(participants) < 2:
                db.rollback()
                return {"ok": False, "error": "expedition_needs_two"}
            marks = ",".join("?" for _ in participants)
            members = db.execute(f"SELECT id,hp,damage,level FROM players WHERE id IN ({marks})", tuple(participants)).fetchall()
            base_hp = max(220, sum(int(p["damage"]) * 5 + int(p["level"]) * 12 for p in members))
            scale = DIFFICULTIES[row["difficulty"]]
            max_hp = max(1, int(base_hp * scale["hp"]))
            team_max = sum(max(1, int(p["hp"])) for p in members)
            state = {"turn": 0, "round": 0, "team_hp": team_max, "team_max_hp": team_max,
                     "enemy_name": "Страж Бездны", "boss_phase": "Первая фаза", "boss_chain": DUNGEON_BOSSES[row["region"]], "dungeon_boss_base_hp": max(1, max_hp // 3), "route_votes": {}, "hazard_votes": {},
                     "reward_credits": 0, "reward_xp": 0, "support_used": []}
            db.execute("UPDATE party_expeditions SET status='active',stage=0,enemy_hp=0,max_hp=?,state=?,updated_at=? WHERE expedition_id=?",
                       (max_hp, json.dumps(state), now, row["expedition_id"]))
        elif row["status"] != "active":
            db.rollback()
            return {"ok": False, "error": "expedition_not_active"}
        elif action in {"route", "hazard"}:
            expected_stage = 0 if action == "route" else 1
            if int(row["stage"]) != expected_stage:
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            key = "route_votes" if action == "route" else "hazard_votes"
            votes = state.setdefault(key, {})
            votes[str(int(user_id))] = choice
            if len(votes) < len(participants):
                db.execute("UPDATE party_expeditions SET state=?,updated_at=? WHERE expedition_id=?",
                           (json.dumps(state), now, row["expedition_id"]))
                db.commit()
                return {"ok": True, "outcome": "vote_pending", "votes_cast": len(votes), "votes_required": len(participants)}
            first = "dangerous" if sum(v == "dangerous" for v in votes.values()) > sum(v == "safe" for v in votes.values()) else "safe"
            if action == "route":
                state["route"] = first
                state["route_votes"] = {}
                db.execute("UPDATE party_expeditions SET stage=1,state=?,updated_at=? WHERE expedition_id=?",
                           (json.dumps(state), now, row["expedition_id"]))
                result = "route_selected"
            else:
                selected = "rush" if sum(v == "rush" for v in votes.values()) > sum(v == "disarm" for v in votes.values()) else "disarm"
                state["hazard"] = selected
                state["hazard_votes"] = {}
                base_boss_hp = max(1, int(state.get("dungeon_boss_base_hp", row["max_hp"] // 3)))
                max_hp = base_boss_hp * 110 // 100 if selected == "rush" else base_boss_hp
                state["enemy_name"] = state.get("boss_chain", DUNGEON_BOSSES[row["region"]])[0]
                state["boss_phase"] = "Первая фаза"
                db.execute("UPDATE party_expeditions SET stage=2,enemy_hp=?,max_hp=?,state=?,updated_at=? WHERE expedition_id=?",
                           (max_hp, max_hp, json.dumps(state), now, row["expedition_id"]))
                result = "boss_unlocked"
            db.commit()
            return {"ok": True, "outcome": result}
        elif action == "support":
            if int(row["stage"]) < 2 or row["status"] != "active":
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            if int(user_id) in {int(value) for value in state.get("support_used", [])}:
                db.rollback()
                return {"ok": False, "error": "expedition_support_used"}
            healer = db.execute("SELECT hero FROM players WHERE id=?" + _lock_clause(), (user_id,)).fetchone()
            if not healer or healer["hero"] != "psionic":
                db.rollback()
                return {"ok": False, "error": "class_skill_mismatch"}
            restored = max(1, int(state["team_max_hp"]) * 20 // 100)
            state["team_hp"] = min(int(state["team_max_hp"]), int(state["team_hp"]) + restored)
            state.setdefault("support_used", []).append(int(user_id))
            db.execute("UPDATE party_expeditions SET state=?,updated_at=? WHERE expedition_id=?",
                       (json.dumps(state), now, row["expedition_id"]))
            db.commit()
            return {"ok": True, "outcome": "support_used", "healed": restored,
                    "team_hp": int(state["team_hp"]), "team_max_hp": int(state["team_max_hp"])}
        elif action == "retreat":
            db.execute("UPDATE party_expeditions SET status='retreated',updated_at=?,completed_at=? WHERE expedition_id=? AND status='active'",
                       (now, now, row["expedition_id"]))
        elif action == "attack":
            if int(row["stage"]) < 2 or int(row["stage"]) > 4:
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            if participants[int(state.get("turn", 0)) % len(participants)] != int(user_id):
                db.rollback()
                return {"ok": False, "error": "not_your_expedition_turn"}
            player = db.execute("SELECT damage,equipment,hero FROM players WHERE id=?" + _lock_clause(), (user_id,)).fetchone()
            damage_bonus = sum(ITEMS.get(item, {}).get("damage", 0) for item in (player["equipment"] or "").split(","))
            damage = max(1, int(player["damage"]) + damage_bonus)
            if player["hero"] == "ninja":
                damage = damage * 115 // 100
            if state.get("route") == "dangerous":
                damage = damage * 110 // 100
            enemy_hp = max(0, int(row["enemy_hp"]) - damage)
            state["turn"] = (int(state.get("turn", 0)) + 1) % len(participants)
            if enemy_hp <= 0 and int(row["stage"]) < 4:
                next_stage = int(row["stage"]) + 1
                boss_names = {3: state.get("boss_chain", DUNGEON_BOSSES[row["region"]])[1], 4: state.get("boss_chain", DUNGEON_BOSSES[row["region"]])[2]}
                boss_scale = {3: 1.25, 4: 1.55}[next_stage]
                base_boss_hp = max(1, int(state.get("dungeon_boss_base_hp", row["max_hp"])))
                next_max_hp = max(1, int(base_boss_hp * boss_scale))
                state["enemy_name"] = boss_names[next_stage]
                state["boss_phase"] = "Первая фаза"
                state["bosses_defeated"] = int(state.get("bosses_defeated", 0)) + 1
                state["turn"] = int(state.get("turn", 0)) % len(participants)
                db.execute("UPDATE party_expeditions SET stage=?,enemy_hp=?,max_hp=?,state=?,updated_at=? WHERE expedition_id=? AND status='active'",
                           (next_stage, next_max_hp, next_max_hp, json.dumps(state), now, row["expedition_id"]))
                outcome = "boss_defeated_next"
            elif enemy_hp <= 0:
                scale = DIFFICULTIES[row["difficulty"]]
                credits = int(scale["credits"] * (1.15 if state.get("route") == "dangerous" else 1.0))
                xp = int(scale["xp"] * (1.15 if row["difficulty"] == "nightmare" else 1.0))
                loot = "abyss_crystal" if row["difficulty"] == "nightmare" else ("beast_hide" if state.get("route") == "dangerous" else "scrap_metal")
                state["reward_credits"], state["reward_xp"] = credits, xp
                state["bosses_defeated"] = 3
                for uid in participants:
                    inserted = db.execute(
                        "INSERT INTO party_expedition_rewards(expedition_id,user_id,credits,xp,created_at) VALUES(?,?,?,?,?) "
                        "ON CONFLICT(expedition_id,user_id) DO NOTHING",
                        (row["expedition_id"], uid, credits, xp, now),
                    )
                    if getattr(inserted, "rowcount", 1):
                        p = db.execute("SELECT xp,level,inventory FROM players WHERE id=?" + _lock_clause(), (uid,)).fetchone()
                        if not p:
                            continue
                        new_xp = int(p["xp"]) + xp
                        new_level = max(1, 1 + new_xp // 500)
                        inventory = [item for item in (p["inventory"] or "").split(",") if item]
                        inventory.append(loot)
                        db.execute("UPDATE players SET xp=?,level=?,credits=credits+?,inventory=? WHERE id=?",
                                   (new_xp, new_level, credits, ",".join(inventory), uid))
                db.execute("UPDATE party_expeditions SET status='completed',enemy_hp=0,state=?,updated_at=?,completed_at=? WHERE expedition_id=? AND status='active'",
                           (json.dumps(state), now, now, row["expedition_id"]))
                outcome = "victory"
            else:
                # The boss retaliates after the last member's turn in each round.
                if int(state["turn"]) == 0:
                    scale = DIFFICULTIES[row["difficulty"]]
                    stage = int(row["stage"])
                    base_damage = {2: 12, 3: 16, 4: 22}[stage]
                    boss_damage = max(1, int(base_damage * scale["damage"]))
                    if enemy_hp <= int(row["max_hp"]) // 2:
                        state["boss_phase"] = "Ярость · усиленные атаки"
                        boss_damage = max(1, boss_damage * 3 // 2)
                    if any(db.execute("SELECT hero FROM players WHERE id=?", (uid,)).fetchone()["hero"] == "cyborg" for uid in participants):
                        boss_damage = max(1, boss_damage * 80 // 100)
                    state["team_hp"] = max(0, int(state["team_hp"]) - boss_damage)
                    state["round"] = int(state.get("round", 0)) + 1
                    if state["team_hp"] <= 0:
                        db.execute("UPDATE party_expeditions SET status='defeated',enemy_hp=?,state=?,updated_at=?,completed_at=? WHERE expedition_id=? AND status='active'",
                                   (enemy_hp, json.dumps(state), now, now, row["expedition_id"]))
                        outcome = "defeat"
                    else:
                        outcome = "boss_retaliated"
                else:
                    outcome = "active"
                db.execute("UPDATE party_expeditions SET enemy_hp=?,state=?,updated_at=? WHERE expedition_id=? AND status='active'",
                           (enemy_hp, json.dumps(state), now, row["expedition_id"]))
            db.commit()
            return {"ok": True, "outcome": outcome, "damage": damage, "enemy_hp": enemy_hp,
                    "max_hp": int(row["max_hp"]), "team_hp": int(state.get("team_hp", 0))}
        db.commit()
        return {"ok": True, "outcome": "updated"}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
