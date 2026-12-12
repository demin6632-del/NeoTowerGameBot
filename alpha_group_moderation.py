"""Persistent moderation state for the private NEXUS alpha-test group.

This store is deliberately separate from player progression and feedback moderation.
"""
import time

from database import connect, DATABASE_URL


def configure_alpha_group(chat_id, admin_id, thread_id):
    db = connect()
    try:
        db.execute(
            """INSERT INTO alpha_group_config(id,chat_id,configured_by,created_at)
               VALUES(1,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 chat_id=excluded.chat_id,
                 configured_by=excluded.configured_by,
                 created_at=excluded.created_at""",
            (int(chat_id), int(admin_id), int(time.time())),
        )
        db.execute(
            """INSERT INTO alpha_group_topic_config(chat_id,thread_id,updated_at)
               VALUES(?,?,?) ON CONFLICT(chat_id) DO UPDATE SET
                 thread_id=excluded.thread_id, updated_at=excluded.updated_at""",
            (int(chat_id), int(thread_id), int(time.time())),
        )
        db.commit()
        return True
    finally:
        db.close()


def get_alpha_topic_id():
    db = connect()
    try:
        row = db.execute(
            "SELECT thread_id FROM alpha_group_topic_config WHERE chat_id=?",
            (int(get_alpha_group_id()),),
        ).fetchone()
        return int(row["thread_id"]) if row else None
    finally:
        db.close()


def get_alpha_admin_id():
    db = connect()
    try:
        row = db.execute("SELECT configured_by FROM alpha_group_config WHERE id=1").fetchone()
        return int(row["configured_by"]) if row else None
    finally:
        db.close()


def get_alpha_group_id():
    db = connect()
    try:
        row = db.execute("SELECT chat_id FROM alpha_group_config WHERE id=1").fetchone()
        return int(row["chat_id"]) if row else None
    finally:
        db.close()


def get_alpha_member_state(chat_id, user_id):
    now = int(time.time())
    db = connect()
    try:
        row = db.execute(
            """SELECT strikes,muted_until,banned_until
               FROM alpha_group_moderation WHERE chat_id=? AND user_id=?""",
            (int(chat_id), int(user_id)),
        ).fetchone()
        if not row:
            return {"strikes": 0, "muted_until": 0, "banned_until": 0,
                    "is_muted": False, "is_banned": False}
        muted_until = int(row["muted_until"] or 0)
        banned_until = int(row["banned_until"] or 0)
        return {
            "strikes": int(row["strikes"] or 0),
            "muted_until": muted_until,
            "banned_until": banned_until,
            "is_muted": muted_until > now,
            "is_banned": banned_until == 0 and int(row["strikes"] or 0) >= 4
                         or banned_until > now,
        }
    finally:
        db.close()


def record_alpha_violation(chat_id, user_id):
    """Escalate: warning, 1h mute, 24h ban, then permanent ban."""
    now = int(time.time())
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """INSERT INTO alpha_group_moderation
               (chat_id,user_id,strikes,muted_until,banned_until,updated_at)
               VALUES(?,?,0,0,0,?) ON CONFLICT(chat_id,user_id) DO NOTHING""",
            (int(chat_id), int(user_id), now),
        )
        lock = " FOR UPDATE" if DATABASE_URL else ""
        row = db.execute(
            "SELECT strikes FROM alpha_group_moderation WHERE chat_id=? AND user_id=?" + lock,
            (int(chat_id), int(user_id)),
        ).fetchone()
        strikes = int(row["strikes"] or 0) + 1
        muted_until = now + 3600 if strikes == 2 else 0
        banned_until = now + 86400 if strikes == 3 else 0
        db.execute(
            """UPDATE alpha_group_moderation
               SET strikes=?,muted_until=?,banned_until=?,updated_at=?
               WHERE chat_id=? AND user_id=?""",
            (strikes, muted_until, banned_until, now, int(chat_id), int(user_id)),
        )
        db.commit()
        if strikes == 1:
            action = "warning"
        elif strikes == 2:
            action = "mute"
        elif strikes == 3:
            action = "ban_24h"
        else:
            action = "ban_permanent"
        return {"strikes": strikes, "action": action,
                "muted_until": muted_until, "banned_until": banned_until}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def create_alpha_appeal(chat_id, user_id, username, message):
    db = connect()
    try:
        params = (int(chat_id), int(user_id), str(username or "")[:64],
                  str(message)[:2000], int(time.time()))
        if DATABASE_URL:
            row = db.execute(
                """INSERT INTO alpha_group_appeals
                   (chat_id,user_id,username,message,created_at)
                   VALUES(?,?,?,?,?) RETURNING id""", params
            ).fetchone()
            appeal_id = row["id"]
        else:
            cur = db.execute(
                """INSERT INTO alpha_group_appeals
                   (chat_id,user_id,username,message,created_at)
                   VALUES(?,?,?,?,?)""", params
            )
            appeal_id = cur.lastrowid
        db.commit()
        return int(appeal_id)
    finally:
        db.close()


def get_alpha_appeal(appeal_id):
    db = connect()
    try:
        return db.execute(
            """SELECT id,chat_id,user_id,username,message,status
               FROM alpha_group_appeals WHERE id=?""",
            (int(appeal_id),),
        ).fetchone()
    finally:
        db.close()


def resolve_alpha_appeal(appeal_id, approved):
    db = connect()
    try:
        row = db.execute(
            """SELECT chat_id,user_id FROM alpha_group_appeals
               WHERE id=? AND status='open'""",
            (int(appeal_id),),
        ).fetchone()
        if not row:
            return None
        now = int(time.time())
        db.execute(
            """UPDATE alpha_group_appeals SET status=?,reviewed_at=?
               WHERE id=? AND status='open'""",
            ("approved" if approved else "rejected", now, int(appeal_id)),
        )
        db.commit()
        return {"chat_id": int(row["chat_id"]), "user_id": int(row["user_id"]),
                "approved": bool(approved)}
    finally:
        db.close()


def reset_alpha_member_state(chat_id, user_id):
    """Clear a member's strike history only after Telegram confirms an appeal unban."""
    db = connect()
    try:
        db.execute(
            "DELETE FROM alpha_group_moderation WHERE chat_id=? AND user_id=?",
            (int(chat_id), int(user_id)),
        )
        db.commit()
    finally:
        db.close()


def claim_alpha_message(chat_id, message_id):
    """Atomically claim a violating Telegram message so webhook retries are ignored."""
    db = connect()
    try:
        cursor = db.execute(
            """INSERT INTO alpha_group_processed_messages(chat_id,message_id,created_at)
               VALUES(?,?,?) ON CONFLICT(chat_id,message_id) DO NOTHING""",
            (int(chat_id), int(message_id), int(time.time())),
        )
        db.commit()
        return cursor.rowcount == 1
    finally:
        db.close()


def release_alpha_message(chat_id, message_id):
    """Release a message claim only when Telegram rejected the moderation action."""
    db = connect()
    try:
        db.execute(
            "DELETE FROM alpha_group_processed_messages WHERE chat_id=? AND message_id=?",
            (int(chat_id), int(message_id)),
        )
        db.commit()
    finally:
        db.close()
