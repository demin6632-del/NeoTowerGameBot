"""Fair, asynchronous player duels for guild members.

Duels use a snapshot of character stats and never modify PvE health, inventory,
credits, XP, equipment, or tower progression.
"""
import json
import time
import uuid

from database import connect, get_player


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


def _active_for_user(db, user_id):
    # Expire unanswered challenges consistently with duel_overview's 24-hour window.
    cutoff = int(time.time()) - 86400
    db.execute(
        "UPDATE pvp_duels SET status='expired',updated_at=? WHERE status='pending' AND created_at<? "
        "AND (challenger_id=? OR opponent_id=?)",
        (int(time.time()), cutoff, int(user_id), int(user_id)),
    )
    return db.execute(
        "SELECT duel_id FROM pvp_duels WHERE (challenger_id=? OR opponent_id=?) "
        "AND status IN ('pending','active') LIMIT 1" + _lock_clause(),
        (int(user_id), int(user_id)),
    ).fetchone()


def _snapshot(player):
    maximum = max(1, int(player["hp"] or 1))
    return {
        "name": player["name"] or "Безымянный",
        "hero": player["hero"] or "cyborg",
        "level": max(1, int(player["level"] or 1)),
        "hp": maximum,
        "max_hp": maximum,
        "damage": max(1, int(player["damage"] or 1)),
        "armor": max(0, int(player["armor"] or 0)),
        "defending": False,
        "skill_used": False,
        "next_power": 1.0,
    }


def create_duel_challenge(challenger_id, opponent_id):
    if type(challenger_id) is not int or type(opponent_id) is not int or challenger_id == opponent_id:
        return {"ok": False, "error": "invalid_duel_opponent"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        if __import__("database").DATABASE_URL:
            db.execute("SELECT id FROM players WHERE id IN (?,?) ORDER BY id FOR UPDATE",
                       (challenger_id, opponent_id)).fetchall()
        challenger = db.execute("SELECT * FROM players WHERE id=?", (challenger_id,)).fetchone()
        opponent = db.execute("SELECT * FROM players WHERE id=?", (opponent_id,)).fetchone()
        if not challenger or not opponent:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        memberships = db.execute(
            "SELECT user_id,guild_id FROM guild_members WHERE user_id IN (?,?)",
            (challenger_id, opponent_id),
        ).fetchall()
        by_user = {int(row["user_id"]): row["guild_id"] for row in memberships}
        if challenger_id not in by_user or opponent_id not in by_user or by_user[challenger_id] != by_user[opponent_id]:
            db.rollback()
            return {"ok": False, "error": "duel_same_guild_required"}
        if _active_for_user(db, challenger_id) or _active_for_user(db, opponent_id):
            db.rollback()
            return {"ok": False, "error": "duel_already_active"}
        duel_id = uuid.uuid4().hex
        state = {"challenger": _snapshot(challenger), "opponent": _snapshot(opponent),
                 "turn_user_id": None, "log": ["Вызов на честную дуэль отправлен."]}
        now = int(time.time())
        db.execute(
            "INSERT INTO pvp_duels(duel_id,challenger_id,opponent_id,status,state,created_at,updated_at) "
            "VALUES(?,?,?,'pending',?,?,?)",
            (duel_id, challenger_id, opponent_id, json.dumps(state, ensure_ascii=False), now, now),
        )
        db.commit()
        return {"ok": True, "duel_id": duel_id, "status": "pending"}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def duel_action(user_id, duel_id, action):
    if type(user_id) is not int or not isinstance(duel_id, str) or len(duel_id) != 32:
        return {"ok": False, "error": "invalid_duel_action"}
    if action not in {"accept", "decline", "attack", "skill", "defend", "surrender"}:
        return {"ok": False, "error": "invalid_duel_action"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        duel = db.execute(
            "SELECT * FROM pvp_duels WHERE duel_id=?" + _lock_clause(), (duel_id,)
        ).fetchone()
        if not duel:
            db.rollback()
            return {"ok": False, "error": "duel_not_found"}
        challenger_id, opponent_id = int(duel["challenger_id"]), int(duel["opponent_id"])
        if user_id not in (challenger_id, opponent_id):
            db.rollback()
            return {"ok": False, "error": "not_duel_participant"}
        state = json.loads(duel["state"])
        now = int(time.time())
        if action in {"accept", "decline"}:
            if duel["status"] == "pending" and int(duel["created_at"]) <= now - 86400:
                db.execute(
                    "UPDATE pvp_duels SET status='expired',updated_at=? WHERE duel_id=? AND status='pending'",
                    (now, duel_id),
                )
                db.commit()
                return {"ok": False, "error": "duel_response_unavailable"}
            if user_id != opponent_id or duel["status"] != "pending":
                db.rollback()
                return {"ok": False, "error": "duel_response_unavailable"}
            if action == "decline":
                db.execute("UPDATE pvp_duels SET status='declined',updated_at=? WHERE duel_id=?", (now, duel_id))
                db.commit()
                return {"ok": True, "status": "declined"}
            state["turn_user_id"] = challenger_id
            state["log"].append("Вызов принят. Первый ход за инициатором дуэли.")
            db.execute("UPDATE pvp_duels SET status='active',state=?,updated_at=? WHERE duel_id=?",
                       (json.dumps(state, ensure_ascii=False), now, duel_id))
            db.commit()
            return {"ok": True, "status": "active", "state": state}
        if duel["status"] != "active":
            db.rollback()
            return {"ok": False, "error": "duel_not_active"}
        if int(state.get("turn_user_id") or 0) != user_id:
            db.rollback()
            return {"ok": False, "error": "not_your_duel_turn"}
        actor_key = "challenger" if user_id == challenger_id else "opponent"
        target_key = "opponent" if actor_key == "challenger" else "challenger"
        actor, target = state[actor_key], state[target_key]
        if action == "surrender":
            state["log"].append(actor["name"] + " признал поражение.")
            state["winner_id"] = target_id = opponent_id if user_id == challenger_id else challenger_id
            db.execute("UPDATE pvp_duels SET status='completed',state=?,updated_at=? WHERE duel_id=?",
                       (json.dumps(state, ensure_ascii=False), now, duel_id))
            db.commit()
            return {"ok": True, "status": "completed", "winner_id": target_id, "state": state}
        if action == "defend":
            actor["defending"] = True
            state["log"].append(actor["name"] + " занял оборонительную стойку.")
        else:
            if action == "skill":
                if actor["skill_used"]:
                    db.rollback()
                    return {"ok": False, "error": "duel_skill_used"}
                actor["skill_used"] = True
                actor["next_power"] = 1.5
            power = float(actor.get("next_power", 1.0))
            raw = max(1, int(actor["damage"] * power))
            mitigation = int(target["armor"] * (0.65 if target.get("defending") else 0.35))
            damage = max(1, raw - mitigation)
            target["hp"] = max(0, int(target["hp"]) - damage)
            actor["next_power"] = 1.0
            target["defending"] = False
            state["log"].append(f"{actor['name']} нанёс {damage} урона.")
            if target["hp"] <= 0:
                state["winner_id"] = user_id
                state["log"].append(target["name"] + " повержен. Победа!")
                db.execute("UPDATE pvp_duels SET status='completed',state=?,updated_at=? WHERE duel_id=?",
                           (json.dumps(state, ensure_ascii=False), now, duel_id))
                db.commit()
                return {"ok": True, "status": "completed", "winner_id": user_id, "state": state}
        state["turn_user_id"] = opponent_id if user_id == challenger_id else challenger_id
        db.execute("UPDATE pvp_duels SET state=?,updated_at=? WHERE duel_id=?",
                   (json.dumps(state, ensure_ascii=False), now, duel_id))
        db.commit()
        return {"ok": True, "status": "active", "state": state}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def duel_overview(user_id):
    db = connect()
    try:
        cutoff = int(time.time()) - 86400
        db.execute(
            "UPDATE pvp_duels SET status='expired',updated_at=? WHERE status='pending' AND created_at<?",
            (int(time.time()), cutoff),
        )
        rows = db.execute(
            """SELECT d.*, a.name AS challenger_name, b.name AS opponent_name
               FROM pvp_duels d
               JOIN players a ON a.id=d.challenger_id
               JOIN players b ON b.id=d.opponent_id
               WHERE (d.challenger_id=? OR d.opponent_id=?)
                 AND d.status IN ('pending','active')
               ORDER BY d.created_at DESC LIMIT 10""",
            (int(user_id), int(user_id)),
        ).fetchall()
        db.commit()
        result = []
        for row in rows:
            state = json.loads(row["state"])
            result.append({
                "id": row["duel_id"], "status": row["status"],
                "challenger_id": int(row["challenger_id"]), "opponent_id": int(row["opponent_id"]),
                "challenger_name": row["challenger_name"] or "Безымянный",
                "opponent_name": row["opponent_name"] or "Безымянный",
                "is_challenger": int(row["challenger_id"]) == int(user_id),
                "state": state,
            })
        return result
    finally:
        db.close()
