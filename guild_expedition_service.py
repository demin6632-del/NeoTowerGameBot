"""Persistent cooperative guild expeditions with shared stages and rewards."""
import json
import time
import uuid

from database import connect
from inventory import ITEMS


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


def _next_active_index(participants, downed, after_index):
    """Return the next standing participant, or None when the party is defeated."""
    if not participants:
        return None
    downed_ids = {int(value) for value in downed}
    for offset in range(1, len(participants) + 1):
        index = (after_index + offset) % len(participants)
        if int(participants[index]) not in downed_ids:
            return index
    return None


def _load_state(row):
    try:
        value = json.loads(row["state"] or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _expedition_row(db, guild_id, lock=False):
    suffix = _lock_clause() if lock else ""
    return db.execute(
        "SELECT * FROM guild_expeditions WHERE guild_id=? "
        "AND status IN ('recruiting','active') ORDER BY updated_at DESC LIMIT 1" + suffix,
        (guild_id,),
    ).fetchone()


def remove_expedition_participant(db, guild_id, user_id):
    """Keep the saved party and turn pointer valid when a member leaves or is removed."""
    row = _expedition_row(db, guild_id, lock=True)
    if not row:
        return
    participants = [int(value) for value in json.loads(row["participants"] or "[]")]
    if int(user_id) not in participants:
        return
    removed_index = participants.index(int(user_id))
    state = _load_state(row)
    turn = int(state.get("turn", 0)) % len(participants) if participants else 0
    participants.pop(removed_index)
    remaining = {str(value) for value in participants}
    for vote_key in ("route_votes", "hazard_votes"):
        votes = state.get(vote_key, {})
        if isinstance(votes, dict):
            state[vote_key] = {key: value for key, value in votes.items() if key in remaining}
    state["tactic_votes"] = {}
    state["round_tactic"] = ""
    state["boss_acted"] = [value for value in state.get("boss_acted", []) if str(int(value)) in remaining]
    if participants:
        if removed_index < turn:
            turn -= 1
        state["turn"] = turn % len(participants)
        status = row["status"]
    else:
        state["turn"] = 0
        status = "abandoned"
    db.execute(
        "UPDATE guild_expeditions SET participants=?,state=?,status=?,updated_at=? WHERE expedition_id=?",
        (json.dumps(participants), json.dumps(state, separators=(",", ":")),
         status, int(time.time()), row["expedition_id"]),
    )


def expedition_overview(user_id):
    db = connect()
    try:
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?", (user_id,)).fetchone()
        if not member:
            return {"available": False, "expedition": None}
        row = _expedition_row(db, member["guild_id"])
        if not row:
            row = db.execute(
                "SELECT * FROM guild_expeditions WHERE guild_id=? "
                "ORDER BY updated_at DESC LIMIT 1", (member["guild_id"],)
            ).fetchone()
        if not row:
            return {"available": True, "expedition": None}
        participants = json.loads(row["participants"] or "[]")
        ids = [int(value) for value in participants]
        names = {}
        if ids:
            placeholders = ",".join("?" for _ in ids)
            player_rows = db.execute(
                f"SELECT id,name,hp,current_hp,hero FROM players WHERE id IN ({placeholders})", tuple(ids)
            ).fetchall()
            names = {int(p["id"]): p["name"] for p in player_rows}
            player_stats = {int(p["id"]): p for p in player_rows}
        state = _load_state(row)
        turn = int(state.get("turn", 0)) % len(ids) if ids else 0
        stages = [
            {"id": "route", "name": "Путь к руинам", "description": "Выберите маршрут экспедиции."},
            {"id": "hazard", "name": "Забытый проход", "description": "Преодолейте древнюю защиту."},
            {"id": "guardian", "name": "Смотритель печати", "description": "Преодолейте промежуточного хранителя и откройте путь к разлому."},
            {"id": "boss", "name": "Страж разлома", "description": "Победите финального хранителя руин."},
        ]
        stage = int(row["stage"])
        return {
            "available": True,
            "expedition": {
                "id": row["expedition_id"], "status": row["status"], "stage": stage,
                "stage_name": "Сбор отряда" if row["status"] == "recruiting" else (
                    "Экспедиция завершена" if row["status"] == "completed" else
                    "Экспедиция прервана" if row["status"] == "retreated" else
                    "Отряд распущен" if row["status"] == "abandoned" else
                    "Отряд пал" if row["status"] == "defeated" else stages[min(stage, 3)]["name"]
                ),
                "stage_description": stages[min(stage, 3)]["description"],
                "stages": stages,
                "participants": [{
                    "id": uid, "name": names.get(uid, "Путник"),
                    "hero": player_stats[uid]["hero"] if uid in player_stats else "cyborg",
                    "role": {"cyborg": "Страж", "ninja": "Штурмовик", "psionic": "Хранитель"}.get(player_stats[uid]["hero"] if uid in player_stats else "cyborg", "Страж"),
                    "role_bonus": {"cyborg": "−20% урона от босса", "ninja": "+15% урона в бою", "psionic": "+10% к лечению союзников"}.get(player_stats[uid]["hero"] if uid in player_stats else "cyborg", "−20% урона от босса"),
                    "hp": int(player_stats[uid]["hp"]) if uid in player_stats else 0,
                    "current_hp": int(player_stats[uid]["current_hp"]) if uid in player_stats else 0,
                    "downed": uid in {int(value) for value in state.get("downed", [])},
                } for uid in ids],
                "is_participant": int(user_id) in ids,
                "is_my_turn": bool(ids and ids[turn] == int(user_id)),
                "turn_name": names.get(ids[turn], "—") if ids else "—",
                "enemy_hp": int(row["enemy_hp"]), "max_hp": int(row["max_hp"]),
                "enemy_name": state.get("enemy_name", "Страж разлома" if stage == 3 else "Смотритель печати"),
                "route": state.get("route"), "tactic": state.get("tactic"),
                "vote_stage": "route" if stage == 0 else "hazard" if stage == 1 else None,
                "votes": ({
                    "safe": sum(1 for value in state.get("route_votes", {}).values() if value == "safe"),
                    "dangerous": sum(1 for value in state.get("route_votes", {}).values() if value == "dangerous"),
                    "cast": len(state.get("route_votes", {})), "required": len(ids),
                    "my_vote": state.get("route_votes", {}).get(str(int(user_id))),
                } if stage == 0 else {
                    "disarm": sum(1 for value in state.get("hazard_votes", {}).values() if value == "disarm"),
                    "rush": sum(1 for value in state.get("hazard_votes", {}).values() if value == "rush"),
                    "cast": len(state.get("hazard_votes", {})), "required": len(ids),
                    "my_vote": state.get("hazard_votes", {}).get(str(int(user_id))),
                } if stage == 1 else None),
                "reward_bonus_pct": int(state.get("reward_bonus_pct", 0)),
                "reward_credits": int(state.get("reward_credits", 0)),
                "reward_xp": int(state.get("reward_xp", 0)),
                "reward_item": state.get("reward_item", ""),
                "reward_item_name": ITEMS.get(state.get("reward_item", ""), {}).get("name", ""),
                "boss_phase": int(state.get("boss_phase", 1)),
                "boss_attack": state.get("boss_attack", ""),
                "boss_round": int(state.get("boss_round", 0)),
                "last_boss_damage": int(state.get("last_boss_damage", 0)),
                "last_boss_target_name": names.get(int(state.get("last_boss_target", 0)), ""),
                "downed": [int(value) for value in state.get("downed", [])],
                "is_downed": int(user_id) in {int(value) for value in state.get("downed", [])},
                "support_used": sorted(int(value) for value in state.get("support_used", [])),
                "my_support_used": int(user_id) in {int(value) for value in state.get("support_used", [])},
                "class_skill_used": sorted(int(value) for value in state.get("class_skill_used", [])),
                "my_class_skill_used": int(user_id) in {int(value) for value in state.get("class_skill_used", [])},
                "my_shadow_strike_ready": str(int(user_id)) in state.get("shadow_strike", {}),
                "taunt_target": int(state.get("taunt_target", 0) or 0),
                "warded": sorted(int(value) for value in state.get("warded", [])),
                "rally_bonus_pct": min(30, int(state.get("rally_bonus_pct", 0))),
                "round_tactic": state.get("round_tactic", ""),
                "tactic_votes": ({
                    "assault": sum(1 for value in state.get("tactic_votes", {}).values() if value == "assault"),
                    "guard": sum(1 for value in state.get("tactic_votes", {}).values() if value == "guard"),
                    "cast": len(state.get("tactic_votes", {})),
                    "required": sum(1 for uid in ids if uid not in {int(value) for value in state.get("downed", [])}),
                    "my_vote": state.get("tactic_votes", {}).get(str(int(user_id))),
                    "locked": bool(state.get("round_tactic")),
                } if stage == 3 and row["status"] == "active" else None),
            },
        }
    finally:
        db.close()


def expedition_action(user_id, action, choice=None):
    if action not in {"start", "join", "depart", "route", "hazard", "tactic", "support", "class_skill", "attack", "retreat"}:
        return {"ok": False, "error": "invalid_expedition_action"}
    if action == "route" and choice not in {"safe", "dangerous"}:
        return {"ok": False, "error": "invalid_expedition_choice"}
    if action == "hazard" and choice not in {"disarm", "rush"}:
        return {"ok": False, "error": "invalid_expedition_choice"}
    if action == "tactic" and choice not in {"assault", "guard"}:
        return {"ok": False, "error": "invalid_expedition_choice"}
    if action == "class_skill" and choice not in {"taunt", "shadow_strike", "group_pulse"}:
        return {"ok": False, "error": "invalid_expedition_choice"}
    if action == "support":
        if not isinstance(choice, str):
            return {"ok": False, "error": "invalid_expedition_choice"}
        if choice != "rally":
            parts = choice.split(":")
            if len(parts) != 2 or parts[0] not in {"heal", "ward"} or not parts[1].isdigit() or int(parts[1]) <= 0:
                return {"ok": False, "error": "invalid_expedition_choice"}

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute(
            "SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)
        ).fetchone()
        if not member:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        guild_id = member["guild_id"]
        if action == "start" and __import__("database").DATABASE_URL:
            # There may be no active expedition row to lock yet. Lock the
            # parent guild row so concurrent starts for different members
            # serialize before checking/creating the guild's active expedition.
            db.execute("SELECT guild_id FROM guilds WHERE guild_id=? FOR UPDATE",
                       (guild_id,)).fetchone()
        row = _expedition_row(db, guild_id, lock=True)

        if action == "start":
            if row:
                db.rollback()
                return {"ok": False, "error": "expedition_exists"}
            player = db.execute("SELECT id FROM players WHERE id=?", (user_id,)).fetchone()
            if not player:
                db.rollback()
                return {"ok": False, "error": "player_not_found"}
            expedition_id = uuid.uuid4().hex
            now = int(time.time())
            db.execute(
                "INSERT INTO guild_expeditions(expedition_id,guild_id,status,stage,participants,state,"
                "enemy_hp,max_hp,updated_at,completed_at) VALUES(?,?,'recruiting',0,?,'{}',0,0,?,NULL)",
                (expedition_id, guild_id, json.dumps([int(user_id)]), now),
            )
            db.commit()
            return {"ok": True, "status": "recruiting", "expedition_id": expedition_id}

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
            db.execute(
                "UPDATE guild_expeditions SET participants=?,updated_at=? WHERE expedition_id=?",
                (json.dumps(participants), int(time.time()), row["expedition_id"]),
            )
            db.commit()
            return {"ok": True, "participants": len(participants)}

        if int(user_id) not in participants:
            db.rollback()
            return {"ok": False, "error": "not_expedition_member"}
        if row["status"] != "active" and action != "depart":
            db.rollback()
            return {"ok": False, "error": "expedition_not_active"}
        state = _load_state(row)
        now = int(time.time())

        if action == "depart":
            if row["status"] != "recruiting":
                db.rollback()
                return {"ok": False, "error": "expedition_not_recruiting"}
            if len(participants) < 2:
                db.rollback()
                return {"ok": False, "error": "expedition_needs_two"}
            state = {"turn": 0, "reward_bonus_pct": 0, "boss_phase": 1,
                      "boss_round": 0, "downed": [], "enemy_name": "", "final_boss_hp": 0,
                      "tactic_votes": {}, "round_tactic": "", "boss_acted": [],
                      "support_used": [], "warded": [], "rally_bonus_pct": 0,
                      "class_skill_used": [], "shadow_strike": {}, "taunt_target": 0}
            db.execute(
                "UPDATE guild_expeditions SET status='active',stage=0,state=?,updated_at=? WHERE expedition_id=?",
                (json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
            )
        elif action == "route":
            if int(row["stage"]) != 0:
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            votes = state.setdefault("route_votes", {})
            votes[str(int(user_id))] = choice
            if len(votes) < len(participants):
                db.execute(
                    "UPDATE guild_expeditions SET state=?,updated_at=? WHERE expedition_id=?",
                    (json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
                )
                db.commit()
                return {"ok": True, "outcome": "vote_pending", "votes_cast": len(votes),
                        "votes_required": len(participants), "my_vote": choice}
            safe_votes = sum(1 for value in votes.values() if value == "safe")
            dangerous_votes = sum(1 for value in votes.values() if value == "dangerous")
            choice = "dangerous" if dangerous_votes > safe_votes else "safe"
            state["route"] = choice
            state["route_votes"] = {}
            state["reward_bonus_pct"] = 25 if choice == "dangerous" else 0
            db.execute(
                "UPDATE guild_expeditions SET stage=1,state=?,updated_at=? WHERE expedition_id=?",
                (json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
            )
        elif action == "hazard":
            if int(row["stage"]) != 1:
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            votes = state.setdefault("hazard_votes", {})
            votes[str(int(user_id))] = choice
            if len(votes) < len(participants):
                db.execute(
                    "UPDATE guild_expeditions SET state=?,updated_at=? WHERE expedition_id=?",
                    (json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
                )
                db.commit()
                return {"ok": True, "outcome": "vote_pending", "votes_cast": len(votes),
                        "votes_required": len(participants), "my_vote": choice}
            disarm_votes = sum(1 for value in votes.values() if value == "disarm")
            rush_votes = sum(1 for value in votes.values() if value == "rush")
            choice = "rush" if rush_votes > disarm_votes else "disarm"
            state["tactic"] = choice
            state["hazard_votes"] = {}
            state["reward_bonus_pct"] = int(state.get("reward_bonus_pct", 0)) + (10 if choice == "disarm" else 15)
            boss = db.execute(
                "SELECT p.id,p.level,p.damage FROM players p WHERE p.id IN (" +
                ",".join("?" for _ in participants) + ")", tuple(participants)
            ).fetchall()
            base_hp = max(360, sum(max(1, int(p["damage"])) * 5 + int(p["level"]) * 20 for p in boss))
            if choice == "rush":
                base_hp = base_hp * 120 // 100
                # The fast route damages each participant, but never knocks them below 1 HP.
                for participant_id in participants:
                    db.execute(
                        """UPDATE players SET current_hp=CASE
                           WHEN current_hp-(CASE WHEN hp/10 > 5 THEN hp/10 ELSE 5 END) < 1 THEN 1
                           ELSE current_hp-(CASE WHEN hp/10 > 5 THEN hp/10 ELSE 5 END) END
                           WHERE id=?""",
                        (participant_id,),
                    )
            if state.get("route") == "dangerous":
                base_hp = base_hp * 125 // 100
            # The first guardian is a shorter encounter; the main guardian remains ahead.
            guardian_hp = max(120, base_hp * 45 // 100)
            state["final_boss_hp"] = base_hp
            state["enemy_name"] = "Смотритель печати"
            state["turn"] = 0
            state["boss_phase"] = 1
            state["boss_round"] = 0
            state["downed"] = []
            state["boss_attack"] = ""
            state["last_boss_damage"] = 0
            state["last_boss_target"] = 0
            db.execute(
                "UPDATE guild_expeditions SET stage=2,enemy_hp=?,max_hp=?,state=?,updated_at=? WHERE expedition_id=?",
                (guardian_hp, guardian_hp, json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
            )
        elif action == "support":
            if int(row["stage"]) != 3:
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            downed = {int(value) for value in state.get("downed", [])}
            if int(user_id) in downed:
                db.rollback()
                return {"ok": False, "error": "expedition_player_down"}
            used = {int(value) for value in state.get("support_used", [])}
            if int(user_id) in used:
                db.rollback()
                return {"ok": False, "error": "expedition_support_used"}
            support, _, target_text = choice.partition(":")
            target_id = int(target_text) if target_text else None
            if support == "rally":
                state["rally_bonus_pct"] = min(30, int(state.get("rally_bonus_pct", 0)) + 15)
                message = "Командный боевой клич усилит следующий натиск отряда."
            else:
                if target_id not in participants:
                    db.rollback()
                    return {"ok": False, "error": "invalid_expedition_target"}
                target = db.execute(
                    "SELECT hp,current_hp FROM players WHERE id=?" + _lock_clause(), (target_id,)
                ).fetchone()
                if not target:
                    db.rollback()
                    return {"ok": False, "error": "player_not_found"}
                if support == "heal":
                    maximum = max(1, int(target["hp"]))
                    current = max(0, min(maximum, int(target["current_hp"] or 0)))
                    restored = max(25, maximum // 4)
                    healer = db.execute("SELECT hero FROM players WHERE id=?", (user_id,)).fetchone()
                    if healer and healer["hero"] == "psionic":
                        restored += maximum // 10
                    new_hp = min(maximum, current + restored)
                    db.execute("UPDATE players SET current_hp=? WHERE id=?", (new_hp, target_id))
                    state["downed"] = [value for value in state.get("downed", []) if int(value) != target_id]
                    if target_id in downed:
                        state["boss_acted"] = sorted({int(value) for value in state.get("boss_acted", [])} | {target_id})
                    message = f"Союзник восстановил {new_hp - current} HP."
                else:
                    if target_id in downed:
                        db.rollback()
                        return {"ok": False, "error": "expedition_target_downed"}
                    warded = {int(value) for value in state.get("warded", [])}
                    warded.add(target_id)
                    state["warded"] = sorted(warded)
                    message = "Защитная печать снизит следующую атаку босса по выбранному союзнику на 50%."
            used.add(int(user_id))
            state["support_used"] = sorted(used)
            db.execute("UPDATE guild_expeditions SET state=?,updated_at=? WHERE expedition_id=?",
                       (json.dumps(state, separators=(",", ":")), now, row["expedition_id"]))
            db.commit()
            return {"ok": True, "outcome": "support_used", "support": support,
                    "target_id": target_id, "message": message,
                    "rally_bonus_pct": min(30, int(state.get("rally_bonus_pct", 0)))}
        elif action == "class_skill":
            if int(row["stage"]) != 3:
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            downed = {int(value) for value in state.get("downed", [])}
            if int(user_id) in downed:
                db.rollback()
                return {"ok": False, "error": "expedition_player_down"}
            used = {int(value) for value in state.get("class_skill_used", [])}
            if int(user_id) in used:
                db.rollback()
                return {"ok": False, "error": "expedition_class_skill_used"}
            player = db.execute("SELECT hero FROM players WHERE id=?" + _lock_clause(), (user_id,)).fetchone()
            hero = player["hero"] if player else ""
            expected = {"cyborg": "taunt", "ninja": "shadow_strike", "psionic": "group_pulse"}.get(hero)
            if choice != expected:
                db.rollback()
                return {"ok": False, "error": "class_skill_mismatch"}
            if choice == "taunt":
                state["taunt_target"] = int(user_id)
                message = "Страж принимает вызов. Следующая контратака босса будет направлена на тебя."
            elif choice == "shadow_strike":
                shadow = state.setdefault("shadow_strike", {})
                shadow[str(int(user_id))] = True
                message = "Теневой выпад готов: следующая атака нанесёт на 50% больше урона."
            else:
                restored_total = 0
                for participant_id in participants:
                    if participant_id in downed:
                        continue
                    target = db.execute("SELECT hp,current_hp FROM players WHERE id=?" + _lock_clause(), (participant_id,)).fetchone()
                    if not target:
                        continue
                    maximum = max(1, int(target["hp"]))
                    current = max(0, min(maximum, int(target["current_hp"] or 0)))
                    new_hp = min(maximum, current + max(1, maximum * 15 // 100))
                    restored_total += new_hp - current
                    db.execute("UPDATE players SET current_hp=? WHERE id=?", (new_hp, participant_id))
                message = f"Пси-импульс восстановил отряду {restored_total} HP."
            used.add(int(user_id))
            state["class_skill_used"] = sorted(used)
            db.execute("UPDATE guild_expeditions SET state=?,updated_at=? WHERE expedition_id=?",
                       (json.dumps(state, separators=(",", ":")), now, row["expedition_id"]))
            db.commit()
            return {"ok": True, "outcome": "class_skill_used", "skill": choice, "message": message}
        elif action == "tactic":
            if int(row["stage"]) != 3:
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            downed = {int(value) for value in state.get("downed", [])}
            if int(user_id) in downed:
                db.rollback()
                return {"ok": False, "error": "expedition_player_down"}
            if state.get("round_tactic"):
                db.rollback()
                return {"ok": False, "error": "expedition_tactic_locked"}
            votes = state.setdefault("tactic_votes", {})
            votes[str(int(user_id))] = choice
            active_ids = {int(value) for value in participants if int(value) not in downed}
            if active_ids.issubset({int(value) for value in votes}):
                assault = sum(1 for value in votes.values() if value == "assault")
                guard = sum(1 for value in votes.values() if value == "guard")
                state["round_tactic"] = "assault" if assault > guard else "guard"
                outcome = "vote_resolved"
            else:
                outcome = "vote_pending"
            db.execute("UPDATE guild_expeditions SET state=?,updated_at=? WHERE expedition_id=?",
                       (json.dumps(state, separators=(",", ":")), now, row["expedition_id"]))
            db.commit()
            return {"ok": True, "outcome": outcome, "votes_cast": len(votes),
                    "votes_required": len(active_ids), "round_tactic": state.get("round_tactic", "")}
        elif action == "retreat":
            db.execute(
                "UPDATE guild_expeditions SET status='retreated',updated_at=? WHERE expedition_id=? AND status='active'",
                (now, row["expedition_id"]),
            )
        elif action == "attack":
            if int(row["stage"]) not in (2, 3):
                db.rollback()
                return {"ok": False, "error": "expedition_wrong_stage"}
            turn = int(state.get("turn", 0)) % len(participants)
            downed = {int(value) for value in state.get("downed", [])}
            if int(user_id) in downed:
                db.rollback()
                return {"ok": False, "error": "expedition_player_down"}
            if int(row["stage"]) == 3 and not state.get("round_tactic"):
                db.rollback()
                return {"ok": False, "error": "expedition_tactic_vote_required"}
            if participants[turn] != int(user_id):
                db.rollback()
                return {"ok": False, "error": "not_your_expedition_turn"}
            player = db.execute(
                "SELECT damage,equipment,hero FROM players WHERE id=?" + _lock_clause(), (user_id,)
            ).fetchone()
            if not player:
                db.rollback()
                return {"ok": False, "error": "player_not_found"}
            bonus = sum(ITEMS.get(item, {}).get("damage", 0)
                        for item in (player["equipment"] or "").split(","))
            damage = max(1, int(player["damage"]) + bonus)
            if player["hero"] == "ninja":
                damage = damage * 115 // 100
            shadow = state.setdefault("shadow_strike", {})
            shadow_ready = str(int(user_id)) in shadow
            if shadow_ready:
                damage = damage * 150 // 100
                shadow.pop(str(int(user_id)), None)
            arsenal = db.execute(
                "SELECT level FROM guild_upgrades WHERE guild_id=? AND upgrade_id='arsenal'", (guild_id,)
            ).fetchone()
            damage = damage * (100 + 5 * min(3, int(arsenal["level"]) if arsenal else 0)) // 100
            if int(row["stage"]) == 3:
                damage = damage * (100 + min(30, int(state.get("rally_bonus_pct", 0)))) // 100
                if state.get("round_tactic") == "assault":
                    damage = damage * 120 // 100
            enemy_hp = max(0, int(row["enemy_hp"]) - damage)
            state["boss_phase"] = (
                2 if int(row["stage"]) == 3 and enemy_hp <= int(row["max_hp"]) // 2
                else int(state.get("boss_phase", 1))
            )

            if enemy_hp <= 0 and int(row["stage"]) == 2:
                final_hp = max(1, int(state.get("final_boss_hp", int(row["max_hp"]) * 2)))
                state["enemy_name"] = "Страж разлома"
                state["boss_phase"] = 1
                state["boss_round"] = 0
                state["boss_attack"] = ""
                state["last_boss_damage"] = 0
                state["last_boss_target"] = 0
                # The final guardian starts a fresh round, independent of who landed
                # the intermediate guardian's killing blow.
                state["boss_acted"] = []
                first_standing = _next_active_index(participants, downed, len(participants) - 1)
                state["turn"] = first_standing if first_standing is not None else 0
                db.execute(
                    "UPDATE guild_expeditions SET stage=3,enemy_hp=?,max_hp=?,state=?,updated_at=? WHERE expedition_id=? AND status='active'",
                    (final_hp, final_hp, json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
                )
                enemy_hp = final_hp
                outcome = "stage_cleared"
            elif enemy_hp <= 0:
                guild = db.execute(
                    "SELECT level,guild_xp,treasury FROM guilds WHERE guild_id=?" + _lock_clause(), (guild_id,)
                ).fetchone()
                reward_rows = db.execute(
                    "SELECT upgrade_id,level FROM guild_upgrades WHERE guild_id=?", (guild_id,)
                ).fetchall()
                ranks = {item["upgrade_id"]: min(3, int(item["level"])) for item in reward_rows}
                base_credits = 200 + int(row["max_hp"]) // 20
                base_xp = 250 + int(row["max_hp"]) // 30
                pct = 100 + int(state.get("reward_bonus_pct", 0))
                credits = base_credits * pct // 100
                xp = base_xp * pct // 100
                credits = credits * (100 + 5 * ranks.get("bounty", 0)) // 100
                xp = xp * (100 + 5 * ranks.get("lore", 0)) // 100
                for participant_id in participants:
                    p = db.execute(
                        "SELECT xp,level,inventory FROM players WHERE id=?" + _lock_clause(), (participant_id,)
                    ).fetchone()
                    if not p:
                        continue
                    new_xp = int(p["xp"]) + xp
                    new_level = max(1, 1 + new_xp // 500)
                    levels = max(0, new_level - int(p["level"]))
                    loot_id = "beast_hide" if state.get("route") == "dangerous" else "scrap_metal"
                    inventory = [item for item in (p["inventory"] or "").split(",") if item]
                    inventory.append(loot_id)
                    db.execute(
                        "UPDATE players SET xp=?,level=?,credits=credits+?,hp=hp+?,damage=damage+?,armor=armor+?,inventory=? WHERE id=?",
                        (new_xp, new_level, credits, 20 * levels, 5 * levels, 3 * levels,
                         ",".join(inventory), participant_id),
                    )
                guild_level = int(guild["level"])
                guild_xp = int(guild["guild_xp"]) + 400
                treasury = int(guild["treasury"]) + 500
                while guild_level < 10 and guild_xp >= guild_level * 500:
                    guild_xp -= guild_level * 500
                    guild_level += 1
                db.execute(
                    "UPDATE guilds SET level=?,guild_xp=?,treasury=? WHERE guild_id=?",
                    (guild_level, guild_xp, treasury, guild_id),
                )
                state["reward_credits"] = credits
                state["reward_xp"] = xp
                state["reward_item"] = "beast_hide" if state.get("route") == "dangerous" else "scrap_metal"
                db.execute(
                    "UPDATE guild_expeditions SET status='completed',enemy_hp=0,state=?,updated_at=?,completed_at=? WHERE expedition_id=? AND status='active'",
                    (json.dumps(state, separators=(",", ":")), now, now, row["expedition_id"]),
                )
                outcome = "victory"
            else:
                # The guardian retaliates once after every complete round of standing heroes.
                next_turn = _next_active_index(participants, downed, turn)
                if int(row["stage"]) == 3:
                    acted = {int(value) for value in state.get("boss_acted", [])}
                    acted.add(int(user_id))
                    active_ids = {int(value) for value in participants if int(value) not in downed}
                    round_finished = bool(active_ids) and active_ids.issubset(acted)
                    state["boss_acted"] = sorted(acted)
                else:
                    round_finished = next_turn is not None and next_turn <= turn
                if round_finished:
                    round_tactic = state.get("round_tactic", "guard") if int(row["stage"]) == 3 else ""
                    if int(row["stage"]) == 3:
                        state["boss_acted"] = []
                        state["tactic_votes"] = {}
                        state["round_tactic"] = ""
                        state["rally_bonus_pct"] = 0
                    # Rotate the guardian's target so damage is shared across the party.
                    taunt_target = int(state.get("taunt_target", 0) or 0)
                    if int(row["stage"]) == 3 and taunt_target in participants and taunt_target not in downed:
                        target_id = taunt_target
                        target_index = participants.index(target_id)
                    else:
                        target_index = _next_active_index(
                            participants, downed,
                            (int(state.get("boss_round", 0)) - 1) % len(participants),
                        )
                        target_id = int(participants[target_index])
                    if int(row["stage"]) == 3:
                        state["taunt_target"] = 0
                    target = db.execute(
                        "SELECT hp,current_hp,armor,level,hero FROM players WHERE id=?" + _lock_clause(),
                        (target_id,),
                    ).fetchone()
                    if target:
                        phase = int(state["boss_phase"])
                        if int(row["stage"]) == 2:
                            state["boss_attack"] = "Разряд древней печати"
                            boss_damage = max(3, 5 + int(target["level"]) - int(target["armor"]) // 4)
                        else:
                            state["boss_attack"] = "Импульс расколотого ядра" if phase >= 2 else "Пульс разлома"
                            boss_damage = max(4, 8 + int(target["level"]) * 2 + (6 if phase >= 2 else 0)
                                              - int(target["armor"]) // 3)
                            if target_id in {int(value) for value in state.get("warded", [])}:
                                boss_damage = max(1, boss_damage // 2)
                                state["warded"] = [value for value in state.get("warded", []) if int(value) != target_id]
                            if round_tactic == "guard":
                                boss_damage = max(1, boss_damage * 65 // 100)
                        if target["hero"] == "cyborg":
                            boss_damage = max(1, boss_damage * 80 // 100)
                        current_hp = max(0, min(int(target["current_hp"]), int(target["hp"])))
                        new_hp = max(0, current_hp - boss_damage)
                        db.execute("UPDATE players SET current_hp=? WHERE id=?", (new_hp, target_id))
                        state["last_boss_damage"] = current_hp - new_hp
                        state["last_boss_target"] = target_id
                        state["boss_round"] = int(state.get("boss_round", 0)) + 1
                        if new_hp <= 0:
                            downed.add(target_id)
                            state["downed"] = sorted(downed)
                        next_standing = (next_turn if int(participants[next_turn]) not in downed
                                         else _next_active_index(participants, downed, next_turn))
                        if next_standing is None:
                            # A wiped party receives the same emergency recovery used by world defeat.
                            for participant_id in participants:
                                db.execute(
                                    "UPDATE players SET current_hp=CASE WHEN hp>0 AND hp/4<1 THEN 1 WHEN hp>0 THEN hp/4 ELSE 0 END WHERE id=?",
                                    (participant_id,),
                                )
                            state["turn"] = 0
                            db.execute(
                                "UPDATE guild_expeditions SET status='defeated',enemy_hp=?,state=?,updated_at=?,completed_at=? WHERE expedition_id=? AND status='active'",
                                (enemy_hp, json.dumps(state, separators=(",", ":")), now, now, row["expedition_id"]),
                            )
                            outcome = "defeat"
                        else:
                            state["turn"] = next_standing
                            db.execute(
                                "UPDATE guild_expeditions SET enemy_hp=?,state=?,updated_at=? WHERE expedition_id=? AND status='active'",
                                (enemy_hp, json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
                            )
                            outcome = "active"
                    else:
                        state["turn"] = next_turn
                        db.execute(
                            "UPDATE guild_expeditions SET enemy_hp=?,state=?,updated_at=? WHERE expedition_id=? AND status='active'",
                            (enemy_hp, json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
                        )
                        outcome = "active"
                else:
                    state["turn"] = next_turn
                    db.execute(
                        "UPDATE guild_expeditions SET enemy_hp=?,state=?,updated_at=? WHERE expedition_id=? AND status='active'",
                        (enemy_hp, json.dumps(state, separators=(",", ":")), now, row["expedition_id"]),
                    )
                    outcome = "active"

            db.commit()
            return {"ok": True, "outcome": outcome, "damage": damage, "enemy_hp": enemy_hp,
                    "max_hp": int(row["max_hp"]), "enemy_name": state.get("enemy_name", ""),
                    "reward_credits": state.get("reward_credits", 0),
                    "reward_xp": state.get("reward_xp", 0), "boss_phase": int(state.get("boss_phase", 1)),
                    "boss_attack": state.get("boss_attack", ""),
                    "last_boss_damage": int(state.get("last_boss_damage", 0))}

        db.commit()
        return {"ok": True, "status": "updated",
                "outcome": "vote_resolved" if action in ("route", "hazard") else "updated"}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
