"""Independent player parties for cooperative world activities."""
import re
import time
import uuid

from database import connect


MAX_PARTY_SIZE = 4
INVITE_CODE_PATTERN = re.compile(r"^[A-F0-9]{6}$")


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


def party_overview(user_id):
    db = connect()
    try:
        membership = db.execute(
            "SELECT party_id,role,joined_at FROM party_members WHERE user_id=?",
            (user_id,),
        ).fetchone()
        if not membership:
            return {"party": None}
        party = db.execute(
            "SELECT party_id,leader_id,invite_code,status,created_at FROM player_parties WHERE party_id=?",
            (membership["party_id"],),
        ).fetchone()
        if not party:
            return {"party": None}
        rows = db.execute(
            """SELECT pm.user_id,pm.role,pm.joined_at,p.name,p.level,p.hero
               FROM party_members pm JOIN players p ON p.id=pm.user_id
               WHERE pm.party_id=?
               ORDER BY CASE WHEN pm.role='leader' THEN 0 ELSE 1 END,pm.joined_at,pm.user_id""",
            (party["party_id"],),
        ).fetchall()
        return {"party": {
            "id": party["party_id"],
            "invite_code": party["invite_code"],
            "status": party["status"],
            "leader_id": int(party["leader_id"]),
            "is_leader": int(party["leader_id"]) == int(user_id),
            "members": [{
                "user_id": int(row["user_id"]),
                "name": row["name"],
                "level": int(row["level"]),
                "hero": row["hero"],
                "role": row["role"],
                "is_me": int(row["user_id"]) == int(user_id),
            } for row in rows],
            "member_count": len(rows),
            "max_members": MAX_PARTY_SIZE,
            "created_at": int(party["created_at"]),
        } }
    finally:
        db.close()


def create_party(user_id):
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute("SELECT id FROM players WHERE id=?" + _lock_clause(), (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        membership = db.execute(
            "SELECT party_id FROM party_members WHERE user_id=?" + _lock_clause(),
            (user_id,),
        ).fetchone()
        if membership:
            db.rollback()
            return {"ok": False, "error": "already_in_party"}
        now = int(time.time())
        party_id = uuid.uuid4().hex
        invite_code = None
        for _ in range(10):
            candidate = uuid.uuid4().hex[:6].upper()
            exists = db.execute(
                "SELECT party_id FROM player_parties WHERE invite_code=?",
                (candidate,),
            ).fetchone()
            if not exists:
                invite_code = candidate
                break
        if not invite_code:
            db.rollback()
            return {"ok": False, "error": "party_code_unavailable"}
        db.execute(
            "INSERT INTO player_parties(party_id,leader_id,invite_code,status,created_at,updated_at) "
            "VALUES(?,?,?,'forming',?,?)",
            (party_id, user_id, invite_code, now, now),
        )
        db.execute(
            "INSERT INTO party_members(party_id,user_id,role,joined_at) VALUES(?,?,'leader',?)",
            (party_id, user_id, now),
        )
        db.commit()
        return {"ok": True, "party_id": party_id, "invite_code": invite_code}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def join_party(user_id, invite_code):
    code = (invite_code or "").strip().upper()
    if not INVITE_CODE_PATTERN.fullmatch(code):
        return {"ok": False, "error": "invalid_party_code"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute(
            "SELECT id FROM players WHERE id=?" + _lock_clause(), (user_id,)
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        membership = db.execute(
            "SELECT party_id FROM party_members WHERE user_id=?" + _lock_clause(),
            (user_id,),
        ).fetchone()
        if membership:
            db.rollback()
            return {"ok": False, "error": "already_in_party"}
        party = db.execute(
            "SELECT party_id,status FROM player_parties WHERE invite_code=?" + _lock_clause(),
            (code,),
        ).fetchone()
        if not party or party["status"] != "forming":
            db.rollback()
            return {"ok": False, "error": "party_not_found"}
        expedition = db.execute(
            "SELECT expedition_id FROM party_expeditions WHERE party_id=? "
            "AND status IN ('recruiting','active') LIMIT 1",
            (party["party_id"],),
        ).fetchone()
        if expedition:
            db.rollback()
            return {"ok": False, "error": "party_expedition_active"}
        count = db.execute(
            "SELECT COUNT(*) AS count FROM party_members WHERE party_id=?",
            (party["party_id"],),
        ).fetchone()["count"]
        if int(count) >= MAX_PARTY_SIZE:
            db.rollback()
            return {"ok": False, "error": "party_full"}
        now = int(time.time())
        db.execute(
            "INSERT INTO party_members(party_id,user_id,role,joined_at) VALUES(?,?,'member',?)",
            (party["party_id"], user_id, now),
        )
        db.execute(
            "UPDATE player_parties SET updated_at=? WHERE party_id=?",
            (now, party["party_id"]),
        )
        db.commit()
        return {"ok": True, "party_id": party["party_id"]}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def leave_party(user_id):
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute(
            "SELECT id FROM players WHERE id=?" + _lock_clause(), (user_id,)
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        membership = db.execute(
            "SELECT party_id,role FROM party_members WHERE user_id=?" + _lock_clause(),
            (user_id,),
        ).fetchone()
        if not membership:
            db.rollback()
            return {"ok": False, "error": "not_in_party"}
        party_id = membership["party_id"]
        expedition = db.execute(
            "SELECT expedition_id FROM party_expeditions WHERE party_id=? AND status IN ('recruiting','active') LIMIT 1",
            (party_id,),
        ).fetchone()
        if expedition:
            db.rollback()
            return {"ok": False, "error": "party_expedition_active"}
        party = db.execute(
            "SELECT leader_id FROM player_parties WHERE party_id=?" + _lock_clause(),
            (party_id,),
        ).fetchone()
        db.execute("DELETE FROM party_members WHERE user_id=?", (user_id,))
        remaining = db.execute(
            "SELECT user_id FROM party_members WHERE party_id=? ORDER BY joined_at,user_id" + _lock_clause(),
            (party_id,),
        ).fetchall()
        if not remaining:
            db.execute("DELETE FROM player_parties WHERE party_id=?", (party_id,))
            db.commit()
            return {"ok": True, "disbanded": True}
        if party and int(party["leader_id"]) == int(user_id):
            successor = int(remaining[0]["user_id"])
            db.execute(
                "UPDATE player_parties SET leader_id=?,updated_at=? WHERE party_id=?",
                (successor, int(time.time()), party_id),
            )
            db.execute(
                "UPDATE party_members SET role=CASE WHEN user_id=? THEN 'leader' ELSE 'member' END WHERE party_id=?",
                (successor, party_id),
            )
        else:
            db.execute(
                "UPDATE player_parties SET updated_at=? WHERE party_id=?",
                (int(time.time()), party_id),
            )
        db.commit()
        return {"ok": True, "disbanded": False}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
