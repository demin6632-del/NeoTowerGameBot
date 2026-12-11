"""Public matchmaking queue for independent cooperative parties."""
import time
import uuid

from database import connect

DIFFICULTIES = {"normal", "hard", "nightmare"}
REGIONS = {"ashlands", "sunken", "solar", "frost", "rift"}
MAX_MATCH_SIZE = 4
QUEUE_TTL_SECONDS = 900


def matchmaking_action(user_id, action, difficulty="normal", region="ashlands"):
    if action not in {"join", "leave", "status"}:
        return {"ok": False, "error": "invalid_matchmaking_action"}
    if action == "join" and (difficulty not in DIFFICULTIES or region not in REGIONS):
        return {"ok": False, "error": "invalid_matchmaking_settings"}

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        if __import__("database").DATABASE_URL:
            # Serialize queue mutations across PostgreSQL workers; no schema lock row is needed.
            db.execute("SELECT pg_advisory_xact_lock(734921004)")
        if action == "join":
            # Share the player-row mutex with party creation/joining so queue
            # membership and party membership cannot be created concurrently.
            player = db.execute(
                "SELECT id FROM players WHERE id=?" +
                (" FOR UPDATE" if __import__("database").DATABASE_URL else ""),
                (user_id,),
            ).fetchone()
            if not player:
                db.rollback()
                return {"ok": False, "error": "player_not_found"}
        now = int(time.time())
        db.execute(
            "DELETE FROM matchmaking_queue WHERE status='waiting' AND queued_at<?",
            (now - QUEUE_TTL_SECONDS,),
        )
        current = db.execute(
            "SELECT * FROM matchmaking_queue WHERE user_id=?",
            (user_id,),
        ).fetchone()
        if current and current["status"] == "matched":
            membership = db.execute(
                "SELECT party_id FROM party_members WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if not membership or membership["party_id"] != current["party_id"]:
                db.execute("DELETE FROM matchmaking_queue WHERE user_id=?", (user_id,))
                current = None

        if action == "status":
            if not current:
                db.commit()
                return {"ok": True, "status": "idle"}
            if current["status"] == "matched":
                party = db.execute(
                    "SELECT invite_code FROM player_parties WHERE party_id=?",
                    (current["party_id"],),
                ).fetchone()
                db.commit()
                return {"ok": True, "status": "matched", "party_code": party["invite_code"] if party else None,
                        "party_id": current["party_id"]}
            db.commit()
            return {"ok": True, "status": "waiting", "difficulty": current["difficulty"],
                    "region": current["region"], "queued_at": int(current["queued_at"])}

        if action == "leave":
            if not current:
                db.commit()
                return {"ok": True, "status": "idle"}
            if current["status"] == "matched":
                db.rollback()
                return {"ok": False, "error": "match_already_found"}
            db.execute("DELETE FROM matchmaking_queue WHERE user_id=? AND status='waiting'", (user_id,))
            db.commit()
            return {"ok": True, "status": "idle"}

        if current:
            if current["status"] == "matched":
                party = db.execute("SELECT invite_code FROM player_parties WHERE party_id=?", (current["party_id"],)).fetchone()
                db.commit()
                return {"ok": True, "status": "matched", "party_code": party["invite_code"] if party else None,
                        "party_id": current["party_id"]}
            if current["difficulty"] != difficulty or current["region"] != region:
                db.rollback()
                return {"ok": False, "error": "already_queued"}
            db.commit()
            return {"ok": True, "status": "waiting"}

        if db.execute("SELECT party_id FROM party_members WHERE user_id=?", (user_id,)).fetchone():
            db.rollback()
            return {"ok": False, "error": "already_in_party"}
        if not db.execute("SELECT id FROM players WHERE id=?", (user_id,)).fetchone():
            db.rollback()
            return {"ok": False, "error": "player_not_found"}

        db.execute(
            "INSERT INTO matchmaking_queue(user_id,difficulty,region,status,queued_at,match_id,party_id) "
            "VALUES(?,?,?,'waiting',?,NULL,NULL)",
            (user_id, difficulty, region, now),
        )
        waiting = db.execute(
            "SELECT user_id FROM matchmaking_queue WHERE status='waiting' AND difficulty=? AND region=? "
            "ORDER BY queued_at,user_id LIMIT ?",
            (difficulty, region, MAX_MATCH_SIZE),
        ).fetchall()
        ids = [int(row["user_id"]) for row in waiting]
        if len(ids) < 2:
            db.commit()
            return {"ok": True, "status": "waiting", "players_found": len(ids), "required": 2}

        match_id = uuid.uuid4().hex
        party_id = uuid.uuid4().hex
        invite_code = None
        for _ in range(12):
            candidate = uuid.uuid4().hex[:6].upper()
            if not db.execute("SELECT 1 FROM player_parties WHERE invite_code=?", (candidate,)).fetchone():
                invite_code = candidate
                break
        if not invite_code:
            db.rollback()
            return {"ok": False, "error": "party_code_unavailable"}

        leader_id = ids[0]
        db.execute(
            "INSERT INTO player_parties(party_id,leader_id,invite_code,status,created_at,updated_at) "
            "VALUES(?,?,?,'forming',?,?)",
            (party_id, leader_id, invite_code, now, now),
        )
        for index, member_id in enumerate(ids):
            db.execute(
                "INSERT INTO party_members(party_id,user_id,role,joined_at) VALUES(?,?,?,?)",
                (party_id, member_id, "leader" if index == 0 else "member", now + index),
            )
        marks = ",".join("?" for _ in ids)
        db.execute(
            f"UPDATE matchmaking_queue SET status='matched',match_id=?,party_id=? WHERE user_id IN ({marks}) AND status='waiting'",
            (match_id, party_id, *ids),
        )
        db.commit()
        return {"ok": True, "status": "matched", "party_id": party_id, "party_code": invite_code,
                "players_found": len(ids), "members": ids}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
