"""Player friendship and private messaging independent of guilds and parties."""
import time
import uuid

from database import connect


def _pair(a, b):
    return (min(int(a), int(b)), max(int(a), int(b)))


def friends_overview(user_id):
    db = connect()
    try:
        uid = int(user_id)
        rows = db.execute(
            """SELECT f.user_low,f.user_high,f.requested_by,f.status,f.created_at,
                      p.id AS other_id,p.name,p.hero,p.level
               FROM player_friendships f
               JOIN players p ON p.id=CASE WHEN f.user_low=? THEN f.user_high ELSE f.user_low END
               WHERE (f.user_low=? OR f.user_high=?) AND f.status IN ('pending','accepted')
               ORDER BY f.updated_at DESC LIMIT 100""",
            (uid, uid, uid),
        ).fetchall()
        friends, incoming, outgoing = [], [], []
        for row in rows:
            item = {"user_id": int(row["other_id"]), "name": row["name"] or "Безымянный",
                    "hero": row["hero"], "level": int(row["level"] or 1)}
            if row["status"] == "accepted":
                friends.append(item)
            elif int(row["requested_by"]) == uid:
                outgoing.append(item)
            else:
                incoming.append(item)
        unread = db.execute(
            "SELECT COUNT(*) AS n FROM player_messages WHERE recipient_id=? AND read_at IS NULL",
            (uid,),
        ).fetchone()
        return {"friends": friends, "incoming": incoming, "outgoing": outgoing,
                "unread": int(unread["n"])}
    finally:
        db.close()


def friend_action(user_id, action, target_id=None, query=None, message=None):
    uid = int(user_id)
    if action == "search":
        term = (query or "").strip()
        if len(term) < 3 or len(term) > 24:
            return {"ok": False, "error": "search_query_too_short"}
        db = connect()
        try:
            rows = db.execute(
                "SELECT id,name,hero,level FROM players WHERE id<>? AND LOWER(name) LIKE LOWER(?) ORDER BY level DESC LIMIT 10",
                (uid, "%" + term + "%"),
            ).fetchall()
            return {"ok": True, "results": [
                {"user_id": int(r["id"]), "name": r["name"] or "Безымянный",
                 "hero": r["hero"], "level": int(r["level"] or 1)} for r in rows
            ]}
        finally:
            db.close()

    if action in {"request", "accept", "decline", "remove", "send", "read"}:
        try:
            target = int(target_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid_friend_target"}
        if target == uid:
            return {"ok": False, "error": "invalid_friend_target"}
    else:
        return {"ok": False, "error": "invalid_friend_action"}

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        low, high = _pair(uid, target)
        # Lock both player rows in a stable order. This serializes all operations
        # for the pair even when no friendship row exists yet (e.g. first request),
        # and prevents a send racing with an unfriend/decline operation.
        lock_suffix = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
        locked_players = db.execute(
            "SELECT id FROM players WHERE id IN (?,?) ORDER BY id" + lock_suffix,
            (low, high),
        ).fetchall()
        if len(locked_players) != 2:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        friendship = db.execute(
            "SELECT * FROM player_friendships WHERE user_low=? AND user_high=?",
            (low, high),
        ).fetchone()
        now = int(time.time())

        if action == "request":
            if friendship:
                db.rollback()
                return {"ok": False, "error": "friendship_already_exists"}
            db.execute(
                "INSERT INTO player_friendships(user_low,user_high,requested_by,status,created_at,updated_at) VALUES(?,?,?,'pending',?,?)",
                (low, high, uid, now, now),
            )
            db.commit()
            return {"ok": True, "status": "pending"}

        if action in {"accept", "decline"}:
            if not friendship or friendship["status"] != "pending" or int(friendship["requested_by"]) == uid:
                db.rollback()
                return {"ok": False, "error": "friend_request_not_found"}
            if action == "accept":
                db.execute(
                    "UPDATE player_friendships SET status='accepted',updated_at=? WHERE user_low=? AND user_high=?",
                    (now, low, high),
                )
            else:
                db.execute("DELETE FROM player_friendships WHERE user_low=? AND user_high=?", (low, high))
            db.commit()
            return {"ok": True, "status": "accepted" if action == "accept" else "declined"}

        if action == "remove":
            if not friendship or friendship["status"] != "accepted":
                db.rollback()
                return {"ok": False, "error": "friend_not_found"}
            db.execute("DELETE FROM player_friendships WHERE user_low=? AND user_high=?", (low, high))
            db.commit()
            return {"ok": True, "status": "removed"}

        if not friendship or friendship["status"] != "accepted":
            db.rollback()
            return {"ok": False, "error": "players_not_friends"}

        if action == "send":
            body = (message or "").strip()
            if not body or len(body) > 500:
                db.rollback()
                return {"ok": False, "error": "invalid_private_message"}
            db.execute(
                "INSERT INTO player_messages(message_id,sender_id,recipient_id,body,created_at,read_at) VALUES(?,?,?,?,?,NULL)",
                (uuid.uuid4().hex, uid, target, body, now),
            )
            db.commit()
            return {"ok": True, "status": "sent"}

        db.execute(
            "UPDATE player_messages SET read_at=? WHERE sender_id=? AND recipient_id=? AND read_at IS NULL",
            (now, target, uid),
        )
        rows = db.execute(
            """SELECT message_id,sender_id,recipient_id,body,created_at,read_at
               FROM player_messages
               WHERE (sender_id=? AND recipient_id=?) OR (sender_id=? AND recipient_id=?)
               ORDER BY created_at DESC LIMIT 50""",
            (uid, target, target, uid),
        ).fetchall()
        db.commit()
        return {"ok": True, "messages": [
            {"id": r["message_id"], "from_me": int(r["sender_id"]) == uid,
             "body": r["body"], "created_at": int(r["created_at"])}
            for r in reversed(rows)
        ]}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
