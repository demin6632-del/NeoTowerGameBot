"""Persistent weekly world boss shared by every player and guild."""
import time
from datetime import datetime, timedelta, timezone

from database import connect


BOSS_NAME = "Колосс Пепельной Бездны"
BOSS_MAX_HP = 50000


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


def _current_period(now):
    current = datetime.fromtimestamp(int(now), timezone.utc)
    monday = (current - timedelta(days=current.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    end = monday + timedelta(days=7)
    return monday.strftime("%G-W%V"), int(monday.timestamp()), int(end.timestamp())


def _settle_event(db, event, now):
    if event["status"] != "active":
        return False
    defeated = int(event["current_hp"]) <= 0
    actions = db.execute(
        "SELECT user_id,guild_id,damage FROM world_boss_actions WHERE event_id=? ORDER BY damage DESC,user_id",
        (event["event_id"],),
    ).fetchall()
    guild_totals = {}
    for action in actions:
        gid = action["guild_id"]
        if gid:
            guild_totals[gid] = guild_totals.get(gid, 0) + int(action["damage"])
    winning_guild = None
    if guild_totals:
        winning_guild = sorted(guild_totals.items(), key=lambda item: (-item[1], item[0]))[0][0]
    for action in actions:
        uid = int(action["user_id"])
        damage = int(action["damage"])
        credits = (250 if defeated else 80) + min(500, damage // (8 if defeated else 20))
        xp = (180 if defeated else 60) + min(300, damage // (12 if defeated else 30))
        marker = db.execute(
            "INSERT OR IGNORE INTO world_boss_rewards(event_id,user_id,credits,xp,created_at) VALUES(?,?,?,?,?)",
            (event["event_id"], uid, credits, xp, now),
        )
        if marker.rowcount == 1:
            db.execute("UPDATE players SET credits=credits+?,xp=xp+? WHERE id=?", (credits, xp, uid))
    # Guild victory rewards are reserved for an actual boss defeat.
    if defeated and winning_guild:
        db.execute(
            "UPDATE guilds SET treasury=treasury+500,guild_xp=guild_xp+300 WHERE guild_id=?",
            (winning_guild,),
        )
    status = "defeated" if defeated else "expired"
    db.execute(
        "UPDATE world_boss_events SET status=?,settled_at=? WHERE event_id=? AND status='active'",
        (status, now, event["event_id"]),
    )
    return True


def _ensure_event(db, now):
    # Settle expired periods before exposing the new weekly encounter.
    expired = db.execute(
        "SELECT * FROM world_boss_events WHERE status='active' AND ends_at<=? ORDER BY starts_at" + _lock_clause(),
        (now,),
    ).fetchall()
    for event in expired:
        _settle_event(db, event, now)
    event_id, starts_at, ends_at = _current_period(now)
    db.execute(
        """INSERT OR IGNORE INTO world_boss_events
           (event_id,name,max_hp,current_hp,status,starts_at,ends_at,settled_at)
           VALUES(?,?,?,?,'active',?,?,NULL)""",
        (event_id, BOSS_NAME, BOSS_MAX_HP, BOSS_MAX_HP, starts_at, ends_at),
    )
    return db.execute("SELECT * FROM world_boss_events WHERE event_id=?" + _lock_clause(), (event_id,)).fetchone()


def world_boss_overview(user_id):
    db = connect()
    try:
        now = int(time.time())
        db.execute("BEGIN IMMEDIATE")
        event = _ensure_event(db, now)
        if event["status"] == "active" and int(event["current_hp"]) <= 0:
            _settle_event(db, event, now)
            event = db.execute("SELECT * FROM world_boss_events WHERE event_id=?", (event["event_id"],)).fetchone()
        mine = db.execute(
            "SELECT damage,attacked_at FROM world_boss_actions WHERE event_id=? AND user_id=?",
            (event["event_id"], int(user_id)),
        ).fetchone()
        rows = db.execute(
            """SELECT a.guild_id,COALESCE(g.name,'Путники без гильдии') AS guild_name,
                      SUM(a.damage) AS damage,COUNT(*) AS participants
               FROM world_boss_actions a LEFT JOIN guilds g ON g.guild_id=a.guild_id
               WHERE a.event_id=? AND a.guild_id IS NOT NULL
               GROUP BY a.guild_id,g.name ORDER BY damage DESC,guild_name LIMIT 5""",
            (event["event_id"],),
        ).fetchall()
        total = db.execute(
            "SELECT COALESCE(SUM(damage),0) AS damage,COUNT(*) AS participants FROM world_boss_actions WHERE event_id=?",
            (event["event_id"],),
        ).fetchone()
        player_rows = db.execute(
            """SELECT a.user_id,COALESCE(p.name,'Безымянный') AS player_name,a.damage
               FROM world_boss_actions a LEFT JOIN players p ON p.id=a.user_id
               WHERE a.event_id=? ORDER BY a.damage DESC,a.user_id LIMIT 10""",
            (event["event_id"],),
        ).fetchall()
        my_rank = None
        if mine:
            my_rank = int(db.execute(
                """SELECT COUNT(*)+1 AS rank FROM world_boss_actions
                   WHERE event_id=? AND (damage>? OR (damage=? AND user_id<?))""",
                (event["event_id"], int(mine["damage"]), int(mine["damage"]), int(user_id)),
            ).fetchone()["rank"])
        db.commit()
        return {
            "id": event["event_id"], "name": event["name"], "status": event["status"],
            "hp": max(0, int(event["current_hp"])), "max_hp": int(event["max_hp"]),
            "starts_at": int(event["starts_at"]), "ends_at": int(event["ends_at"]),
            "my_damage": int(mine["damage"]) if mine else 0, "has_attacked": bool(mine),
            "total_damage": int(total["damage"]), "participants": int(total["participants"]),
            "guild_ranking": [{"name": row["guild_name"], "damage": int(row["damage"]),
                               "participants": int(row["participants"])} for row in rows],
            "player_ranking": [{"name": row["player_name"], "damage": int(row["damage"]),
                                "is_me": int(row["user_id"]) == int(user_id)}
                               for row in player_rows],
            "my_rank": my_rank,
            "reward": "250+ кредитов и 180+ XP за победу; 80+ кредитов и 60+ XP при завершении недели. Лучшая гильдия получает 500 в казну и 300 опыта гильдии."
        }
    finally:
        db.close()


def world_boss_attack(user_id):
    if type(user_id) is not int or user_id <= 0:
        return {"ok": False, "error": "invalid_world_boss_action"}
    db = connect()
    try:
        now = int(time.time())
        db.execute("BEGIN IMMEDIATE")
        event = _ensure_event(db, now)
        if event["status"] != "active":
            db.commit()
            return {"ok": False, "error": "world_boss_finished"}
        if int(event["ends_at"]) <= now:
            _settle_event(db, event, now)
            db.commit()
            return {"ok": False, "error": "world_boss_finished"}
        existing = db.execute(
            "SELECT 1 FROM world_boss_actions WHERE event_id=? AND user_id=?",
            (event["event_id"], user_id),
        ).fetchone()
        if existing:
            db.rollback()
            return {"ok": False, "error": "world_boss_action_used"}
        player = db.execute(
            "SELECT damage,armor,level FROM players WHERE id=?",
            (user_id,),
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        membership = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?", (user_id,)).fetchone()
        guild_id = membership["guild_id"] if membership else None
        damage = max(25, int(player["damage"] or 1) * 10 +
                     int(player["armor"] or 0) * 3 + int(player["level"] or 1) * 8)
        damage = min(damage, int(event["current_hp"]))
        db.execute(
            "INSERT INTO world_boss_actions(event_id,user_id,guild_id,damage,attacked_at) VALUES(?,?,?,?,?)",
            (event["event_id"], user_id, guild_id, damage, now),
        )
        remaining = max(0, int(event["current_hp"]) - damage)
        db.execute(
            "UPDATE world_boss_events SET current_hp=? WHERE event_id=? AND status='active'",
            (remaining, event["event_id"]),
        )
        outcome = "hit"
        if remaining <= 0:
            event = db.execute("SELECT * FROM world_boss_events WHERE event_id=?", (event["event_id"],)).fetchone()
            _settle_event(db, event, now)
            outcome = "victory"
        db.commit()
        return {"ok": True, "damage": damage, "remaining_hp": remaining, "outcome": outcome}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
