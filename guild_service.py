"""Guild membership, guild board, and player-to-player item trading."""
import re
import time
import uuid

from database import connect, get_player
from inventory import ITEMS


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


def guild_overview(user_id):
    db = connect()
    try:
        membership = db.execute(
            "SELECT guild_id, role FROM guild_members WHERE user_id=?", (user_id,)
        ).fetchone()
        if not membership:
            return {"guild": None, "messages": [], "members": []}
        guild = db.execute("SELECT * FROM guilds WHERE guild_id=?", (membership["guild_id"],)).fetchone()
        members = db.execute(
            """SELECT gm.user_id, gm.role, p.name, p.level, p.floor
               FROM guild_members gm JOIN players p ON p.id=gm.user_id
               WHERE gm.guild_id=? ORDER BY CASE WHEN gm.role='leader' THEN 0 ELSE 1 END, gm.joined_at""",
            (membership["guild_id"],),
        ).fetchall()
        messages = db.execute(
            """SELECT gm.message, gm.created_at, p.name
               FROM guild_messages gm JOIN players p ON p.id=gm.user_id
               WHERE gm.guild_id=? ORDER BY gm.created_at DESC LIMIT 20""",
            (membership["guild_id"],),
        ).fetchall()
        return {
            "guild": {"id": guild["guild_id"], "name": guild["name"],
                      "role": membership["role"], "leader_id": guild["leader_id"]},
            "members": [dict(row) for row in members],
            "messages": [dict(row) for row in reversed(messages)],
        }
    finally:
        db.close()


def create_guild(user_id, name):
    name = " ".join((name or "").split())
    if not 3 <= len(name) <= 24 or not re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9 _-]+", name):
        return {"ok": False, "error": "invalid_guild_name"}
    guild_id = uuid.uuid4().hex[:8].upper()
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)).fetchone()
        if member:
            db.rollback()
            return {"ok": False, "error": "already_in_guild"}
        exists = db.execute("SELECT guild_id FROM guilds WHERE lower(name)=lower(?)", (name,)).fetchone()
        if exists:
            db.rollback()
            return {"ok": False, "error": "guild_name_taken"}
        db.execute("INSERT INTO guilds(guild_id,name,leader_id,created_at) VALUES(?,?,?,?)",
                   (guild_id, name, user_id, int(time.time())))
        db.execute("INSERT INTO guild_members(user_id,guild_id,role,joined_at) VALUES(?,?,?,?)",
                   (user_id, guild_id, "leader", int(time.time())))
        db.commit()
        return {"ok": True, "guild_id": guild_id, "name": name}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def join_guild(user_id, guild_id):
    guild_id = (guild_id or "").strip().upper()
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)).fetchone()
        if member:
            db.rollback()
            return {"ok": False, "error": "already_in_guild"}
        guild = db.execute("SELECT guild_id FROM guilds WHERE guild_id=?" + _lock_clause(), (guild_id,)).fetchone()
        if not guild:
            db.rollback()
            return {"ok": False, "error": "guild_not_found"}
        count = db.execute("SELECT COUNT(*) AS count FROM guild_members WHERE guild_id=?", (guild_id,)).fetchone()["count"]
        if int(count) >= 20:
            db.rollback()
            return {"ok": False, "error": "guild_full"}
        db.execute("INSERT INTO guild_members(user_id,guild_id,role,joined_at) VALUES(?,?,?,?)",
                   (user_id, guild_id, "member", int(time.time())))
        db.commit()
        return {"ok": True, "guild_id": guild_id}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def leave_guild(user_id):
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute("SELECT guild_id,role FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)).fetchone()
        if not member:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        count = db.execute("SELECT COUNT(*) AS count FROM guild_members WHERE guild_id=?", (member["guild_id"],)).fetchone()["count"]
        if member["role"] == "leader" and int(count) > 1:
            db.rollback()
            return {"ok": False, "error": "leader_must_transfer"}
        db.execute("DELETE FROM guild_members WHERE user_id=?", (user_id,))
        if member["role"] == "leader":
            db.execute("DELETE FROM guilds WHERE guild_id=?", (member["guild_id"],))
            db.execute("DELETE FROM guild_messages WHERE guild_id=?", (member["guild_id"],))
        db.commit()
        return {"ok": True}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def post_guild_message(user_id, message):
    message = (message or "").strip()
    if not message or len(message) > 500:
        return {"ok": False, "error": "invalid_message"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?", (user_id,)).fetchone()
        if not member:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        db.execute("INSERT INTO guild_messages(message_id,guild_id,user_id,message,created_at) VALUES(?,?,?,?,?)",
                   (uuid.uuid4().hex, member["guild_id"], user_id, message, int(time.time())))
        db.commit()
        return {"ok": True}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def trade_offers():
    db = connect()
    try:
        rows = db.execute(
            """SELECT t.offer_id,t.seller_id,t.item_id,t.created_at,p.name AS seller_name
               FROM trade_offers t JOIN players p ON p.id=t.seller_id
               WHERE t.status='open' ORDER BY t.created_at DESC LIMIT 50"""
        ).fetchall()
        return [{
            "id": row["offer_id"], "seller_id": row["seller_id"],
            "seller_name": row["seller_name"], "item_id": row["item_id"],
            "item_name": ITEMS.get(row["item_id"], {}).get("name", row["item_id"]),
            "created_at": row["created_at"],
        } for row in rows]
    finally:
        db.close()


def create_trade_offer(user_id, item_id):
    if item_id not in ITEMS:
        return {"ok": False, "error": "unknown_item"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute("SELECT inventory,equipment FROM players WHERE id=?" + _lock_clause(), (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        equipment = [value for value in (player["equipment"] or "").split(",") if value]
        if item_id not in inventory:
            db.rollback()
            return {"ok": False, "error": "item_not_owned"}
        if item_id in equipment:
            db.rollback()
            return {"ok": False, "error": "item_equipped"}
        offer_id = uuid.uuid4().hex[:12].upper()
        now = int(time.time())
        db.execute("INSERT INTO trade_offers(offer_id,seller_id,buyer_id,item_id,status,created_at,updated_at) VALUES(?,?,NULL,?,'open',?,?)",
                   (offer_id, user_id, item_id, now, now))
        db.commit()
        return {"ok": True, "offer_id": offer_id}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def accept_trade(user_id, offer_id):
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        offer = db.execute("SELECT * FROM trade_offers WHERE offer_id=?" + _lock_clause(), (offer_id,)).fetchone()
        if not offer or offer["status"] != "open":
            db.rollback()
            return {"ok": False, "error": "offer_unavailable"}
        if int(offer["seller_id"]) == int(user_id):
            db.rollback()
            return {"ok": False, "error": "cannot_buy_own_offer"}
        seller = db.execute("SELECT inventory,equipment FROM players WHERE id=?" + _lock_clause(), (offer["seller_id"],)).fetchone()
        buyer = db.execute("SELECT inventory FROM players WHERE id=?" + _lock_clause(), (user_id,)).fetchone()
        if not seller or not buyer:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        seller_items = [value for value in (seller["inventory"] or "").split(",") if value]
        seller_equipment = [value for value in (seller["equipment"] or "").split(",") if value]
        buyer_items = [value for value in (buyer["inventory"] or "").split(",") if value]
        item_id = offer["item_id"]
        if item_id not in seller_items:
            db.rollback()
            return {"ok": False, "error": "item_no_longer_owned"}
        if item_id in seller_equipment:
            db.rollback()
            return {"ok": False, "error": "item_equipped"}
        if item_id in buyer_items and ITEMS[item_id]["type"] not in ("material", "consumable"):
            db.rollback()
            return {"ok": False, "error": "buyer_already_owns_item"}
        seller_items.remove(item_id)
        buyer_items.append(item_id)
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(seller_items), offer["seller_id"]))
        db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(buyer_items), user_id))
        db.execute("UPDATE trade_offers SET status='accepted',buyer_id=?,updated_at=? WHERE offer_id=?",
                   (user_id, int(time.time()), offer_id))
        db.commit()
        return {"ok": True, "item_id": item_id}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
