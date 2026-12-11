"""Rotating weekly regional event shared by solo players and every guild."""
import time
from datetime import datetime, timedelta, timezone

from database import connect

REGIONS = [
    ("ashlands", "Пепельные земли", "Пробудившийся пепельный разлом"),
    ("sunken", "Затонувшие топи", "Заражение Чёрных топей"),
    ("solar", "Солнечные руины", "Осквернённый солнечный источник"),
    ("frost", "Северные пределы", "Пробуждение ледяного сердца"),
    ("abyss", "Бездна", "Разрыв печати Бездны"),
]
EVENT_TARGET = 30000
EVENT_DURATION = 7 * 24 * 60 * 60


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


def _period(now):
    current = datetime.fromtimestamp(int(now), timezone.utc)
    start = (current - timedelta(days=current.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    end = start + timedelta(days=7)
    period_key = start.strftime("%G-W%V")
    week_number = int(start.strftime("%V"))
    region_id, region_name, event_name = REGIONS[(week_number - 1) % len(REGIONS)]
    return period_key, region_id, region_name, event_name, int(start.timestamp()), int(end.timestamp())


def _settle(db, event, now):
    if event["status"] != "active":
        return False
    completed = int(event["current_score"]) >= int(event["target_score"])
    actions = db.execute(
        "SELECT user_id,guild_id,score FROM world_event_actions WHERE event_id=? ORDER BY score DESC,user_id",
        (event["event_id"],),
    ).fetchall()
    guild_totals = {}
    for action in actions:
        gid = action["guild_id"]
        if gid:
            guild_totals[gid] = guild_totals.get(gid, 0) + int(action["score"])
    winning_guild = None
    if guild_totals:
        winning_guild = sorted(guild_totals.items(), key=lambda item: (-item[1], item[0]))[0][0]
    for action in actions:
        uid, score = int(action["user_id"]), int(action["score"])
        credits = (180 if completed else 90) + min(350, score // 10)
        xp = (120 if completed else 60) + min(250, score // 15)
        marker = db.execute(
            "INSERT OR IGNORE INTO world_event_rewards(event_id,user_id,credits,xp,created_at) VALUES(?,?,?,?,?)",
            (event["event_id"], uid, credits, xp, now),
        )
        if marker.rowcount == 1:
            db.execute("UPDATE players SET credits=credits+?,xp=xp+? WHERE id=?", (credits, xp, uid))
    if completed and winning_guild:
        db.execute(
            "UPDATE guilds SET treasury=treasury+400,guild_xp=guild_xp+250 WHERE guild_id=?",
            (winning_guild,),
        )
    status = "completed" if completed else "expired"
    db.execute(
        "UPDATE world_events SET status=?,settled_at=? WHERE event_id=? AND status='active'",
        (status, now, event["event_id"]),
    )
    return True


def _ensure_event(db, now):
    for expired in db.execute(
        "SELECT * FROM world_events WHERE status='active' AND ends_at<=? ORDER BY starts_at" + _lock_clause(),
        (now,),
    ).fetchall():
        _settle(db, expired, now)
    event_id, region_id, region_name, event_name, starts_at, ends_at = _period(now)
    db.execute(
        """INSERT OR IGNORE INTO world_events
           (event_id,region_id,name,target_score,current_score,status,starts_at,ends_at,settled_at)
           VALUES(?,?,?,?,0,'active',?,?,NULL)""",
        (event_id, region_id, event_name, EVENT_TARGET, starts_at, ends_at),
    )
    return db.execute("SELECT * FROM world_events WHERE event_id=?" + _lock_clause(), (event_id,)).fetchone()


def world_event_overview(user_id):
    db = connect()
    try:
        now = int(time.time())
        db.execute("BEGIN IMMEDIATE")
        event = _ensure_event(db, now)
        if event["status"] == "active" and int(event["current_score"]) >= int(event["target_score"]):
            _settle(db, event, now)
            event = db.execute("SELECT * FROM world_events WHERE event_id=?", (event["event_id"],)).fetchone()
        mine = db.execute(
            "SELECT score FROM world_event_actions WHERE event_id=? AND user_id=?",
            (event["event_id"], int(user_id)),
        ).fetchone()
        totals = db.execute(
            """SELECT a.guild_id,COALESCE(g.name,'Путники без гильдии') AS guild_name,
                      SUM(a.score) AS score,COUNT(*) AS participants
               FROM world_event_actions a LEFT JOIN guilds g ON g.guild_id=a.guild_id
               WHERE a.event_id=? AND a.guild_id IS NOT NULL
               GROUP BY a.guild_id,g.name ORDER BY score DESC,guild_name LIMIT 5""",
            (event["event_id"],),
        ).fetchall()
        participants = db.execute(
            "SELECT COUNT(*) AS n FROM world_event_actions WHERE event_id=?",
            (event["event_id"],),
        ).fetchone()["n"]
        my_rank = None
        if mine:
            my_rank = int(db.execute(
                """SELECT COUNT(*)+1 AS rank FROM world_event_actions
                   WHERE event_id=? AND (score>? OR (score=? AND user_id<?))""",
                (event["event_id"], int(mine["score"]), int(mine["score"]), int(user_id)),
            ).fetchone()["rank"])
        period = _period(now)
        db.commit()
        return {
            "id": event["event_id"], "region_id": event["region_id"],
            "region_name": period[2], "name": event["name"], "status": event["status"],
            "target_score": int(event["target_score"]), "current_score": int(event["current_score"]),
            "starts_at": int(event["starts_at"]), "ends_at": int(event["ends_at"]),
            "participants": int(participants), "has_contributed": bool(mine),
            "my_score": int(mine["score"]) if mine else 0, "my_rank": my_rank,
            "guild_ranking": [{"name": row["guild_name"], "score": int(row["score"]),
                               "participants": int(row["participants"])} for row in totals],
            "description": "Общий вызов для всех путников и гильдий. Каждый герой может внести один вклад за неделю; общий прогресс открывает награды всем участникам.",
            "reward": "За участие: 90+ кредитов и 60+ XP. При успехе: 180+ кредитов и 120+ XP; гильдия-лидер дополнительно получает 400 в казну и 250 опыта гильдии."
        }
    finally:
        db.close()


def world_event_contribute(user_id):
    if type(user_id) is not int or user_id <= 0:
        return {"ok": False, "error": "invalid_world_event_action"}
    db = connect()
    try:
        now = int(time.time())
        db.execute("BEGIN IMMEDIATE")
        event = _ensure_event(db, now)
        if event["status"] != "active" or int(event["ends_at"]) <= now:
            if event["status"] == "active":
                _settle(db, event, now)
            db.commit()
            return {"ok": False, "error": "world_event_finished"}
        if db.execute(
            "SELECT 1 FROM world_event_actions WHERE event_id=? AND user_id=?",
            (event["event_id"], user_id),
        ).fetchone():
            db.rollback()
            return {"ok": False, "error": "world_event_action_used"}
        player = db.execute(
            "SELECT damage,armor,level FROM players WHERE id=?", (user_id,)
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        membership = db.execute(
            "SELECT guild_id FROM guild_members WHERE user_id=?", (user_id,)
        ).fetchone()
        guild_id = membership["guild_id"] if membership else None
        score = max(25, int(player["damage"] or 1) * 5 +
                    int(player["armor"] or 0) * 2 + int(player["level"] or 1) * 10)
        score = min(score, int(event["target_score"]) - int(event["current_score"]))
        db.execute(
            "INSERT INTO world_event_actions(event_id,user_id,guild_id,score,acted_at) VALUES(?,?,?,?,?)",
            (event["event_id"], user_id, guild_id, score, now),
        )
        current = int(event["current_score"]) + score
        db.execute(
            "UPDATE world_events SET current_score=? WHERE event_id=? AND status='active'",
            (current, event["event_id"]),
        )
        outcome = "contributed"
        if current >= int(event["target_score"]):
            event = db.execute("SELECT * FROM world_events WHERE event_id=?", (event["event_id"],)).fetchone()
            _settle(db, event, now)
            outcome = "completed"
        db.commit()
        return {"ok": True, "score": score, "current_score": current, "outcome": outcome}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
