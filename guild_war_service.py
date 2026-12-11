"""Guild territorial wars. One contribution per member, 24-hour rounds, idempotent settlement."""
import json
import time
import uuid

from database import connect

TERRITORIES = [
    {"id":"ashlands","name":"Пепельные пустоши","region":"Пепельные земли","level":1},
    {"id":"sunken","name":"Затонувший рубеж","region":"Затонувшие топи","level":5},
    {"id":"solar","name":"Солнечный бастион","region":"Солнечные руины","level":10},
    {"id":"frost","name":"Ледяная цитадель","region":"Северные пределы","level":15},
    {"id":"rift","name":"Разлом бездны","region":"Бездна","level":20},
]
WAR_DURATION = 86400


def _season_key(now):
    year = time.gmtime(now).tm_year
    month = time.gmtime(now).tm_mon
    return f"{year}-S{(month - 1) // 3 + 1}"


def _add_season_score(db, guild_id, points, now, field=None):
    season = _season_key(now)
    db.execute(
        "INSERT INTO guild_season_scores(season_key,guild_id,points,territory_wins,territory_defenses,contributions,updated_at) "
        "VALUES(?,?,0,0,0,0,?) ON CONFLICT(season_key,guild_id) DO NOTHING",
        (season, guild_id, now),
    )
    column = field if field in ("territory_wins", "territory_defenses", "contributions") else None
    if column:
        db.execute(
            f"UPDATE guild_season_scores SET points=points+?,{column}={column}+1,updated_at=? "
            "WHERE season_key=? AND guild_id=?", (int(points), now, season, guild_id)
        )
    else:
        db.execute(
            "UPDATE guild_season_scores SET points=points+?,updated_at=? WHERE season_key=? AND guild_id=?",
            (int(points), now, season, guild_id)
        )


def _settle_completed_seasons(db, now):
    current = _season_key(now)
    seasons = db.execute(
        "SELECT DISTINCT season_key FROM guild_season_scores WHERE season_key<? ORDER BY season_key",
        (current,),
    ).fetchall()
    rewards = ((1, 1500, 750), (2, 900, 450), (3, 500, 250))
    for season_row in seasons:
        season = season_row["season_key"]
        already = db.execute(
            "SELECT 1 FROM guild_season_settlements WHERE season_key=?", (season,)
        ).fetchone()
        if already:
            continue
        # Reserve the season settlement before paying rewards. The unique
        # season key makes this a cross-worker idempotency gate on PostgreSQL.
        claim = db.execute(
            "INSERT INTO guild_season_settlements(season_key,settled_at,participant_count) "
            "VALUES(?,?,0) ON CONFLICT(season_key) DO NOTHING",
            (season, now),
        )
        if claim.rowcount != 1:
            continue
        standings = db.execute(
            "SELECT guild_id FROM guild_season_scores WHERE season_key=? "
            "ORDER BY points DESC,updated_at ASC,guild_id ASC LIMIT 3", (season,)
        ).fetchall()
        for index, row in enumerate(standings):
            rank = index + 1
            _, treasury, guild_xp = rewards[index]
            db.execute(
                "INSERT INTO guild_season_rewards(season_key,guild_id,rank,treasury_reward,xp_reward,settled_at) "
                "VALUES(?,?,?,?,?,?) ON CONFLICT(season_key,guild_id) DO NOTHING",
                (season, row["guild_id"], rank, treasury, guild_xp, now),
            )
            db.execute(
                "UPDATE guilds SET treasury=treasury+?,guild_xp=guild_xp+? WHERE guild_id=? "
                "AND EXISTS(SELECT 1 FROM guild_season_rewards WHERE season_key=? AND guild_id=?)",
                (treasury, guild_xp, row["guild_id"], season, row["guild_id"]),
            )
        db.execute(
            "UPDATE guild_season_settlements SET participant_count=? WHERE season_key=?",
            (len(standings), season),
        )


def _expire_pending(db, now):
    """Release territories held by unanswered war declarations after 24 hours."""
    db.execute(
        "UPDATE guild_wars SET status='expired',updated_at=? "
        "WHERE status='pending' AND ends_at<=?",
        (now, now),
    )


def _finish_expired(db, war, now):
    if war["status"] != "active" or int(war["ends_at"]) > now:
        return
    attacker_score, defender_score = int(war["attacker_score"]), int(war["defender_score"])
    # The defending guild keeps the territory on a tie.
    winner_id = war["attacker_guild_id"] if attacker_score > defender_score else war["defender_guild_id"]
    # Claim settlement before applying rewards. The conditional update is the
    # idempotency gate when multiple PostgreSQL workers process the same expiry.
    claimed = db.execute(
        "UPDATE guild_wars SET status='completed',winner_guild_id=?,updated_at=? "
        "WHERE war_id=? AND status='active' AND ends_at<=?",
        (winner_id, now, war["war_id"], now),
    )
    if claimed.rowcount != 1:
        return
    territory = db.execute("SELECT owner_guild_id FROM guild_territories WHERE territory_id=?",
                           (war["territory_id"],)).fetchone()
    if territory is not None:
        db.execute("UPDATE guild_territories SET owner_guild_id=?,updated_at=? WHERE territory_id=?",
                   (winner_id, now, war["territory_id"]))
    db.execute("UPDATE guilds SET treasury=treasury+300,guild_xp=guild_xp+250 WHERE guild_id=?",
               (winner_id,))
    winning_field = "territory_wins" if winner_id == war["attacker_guild_id"] else "territory_defenses"
    _add_season_score(db, winner_id, 100 if winning_field == "territory_wins" else 75, now, winning_field)


def _territory_rows(db):
    rows = db.execute(
        """SELECT t.territory_id,t.owner_guild_id,t.updated_at,g.name AS owner_name
           FROM guild_territories t LEFT JOIN guilds g ON g.guild_id=t.owner_guild_id
           ORDER BY t.territory_id"""
    ).fetchall()
    by_id = {row["territory_id"]: row for row in rows}
    return [{
        **item,
        "owner_guild_id": by_id[item["id"]]["owner_guild_id"] if item["id"] in by_id else None,
        "owner_name": by_id[item["id"]]["owner_name"] if item["id"] in by_id else None,
    } for item in TERRITORIES]


def war_overview(user_id):
    db = connect()
    try:
        now = int(time.time())
        db.execute("BEGIN IMMEDIATE")
        _expire_pending(db, now)
        for war in db.execute("SELECT * FROM guild_wars WHERE status='active' AND ends_at<=?", (now,)).fetchall():
            _finish_expired(db, war, now)
        _settle_completed_seasons(db, now)
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?", (int(user_id),)).fetchone()
        if not member:
            season = _season_key(now)
            ranking = db.execute(
                "SELECT s.guild_id,g.name,s.points,s.territory_wins,s.territory_defenses,s.contributions "
                "FROM guild_season_scores s JOIN guilds g ON g.guild_id=s.guild_id "
                "WHERE s.season_key=? ORDER BY s.points DESC,s.updated_at ASC LIMIT 10", (season,)
            ).fetchall()
            db.commit()
            return {"territories": _territory_rows(db), "wars": [], "guild_id": None,
                    "season": {"key": season, "ranking": [dict(row) for row in ranking], "my_rank": None}}
        gid = member["guild_id"]
        wars = db.execute(
            """SELECT w.*, a.name AS attacker_name,d.name AS defender_name
               FROM guild_wars w JOIN guilds a ON a.guild_id=w.attacker_guild_id
               JOIN guilds d ON d.guild_id=w.defender_guild_id
               WHERE (w.attacker_guild_id=? OR w.defender_guild_id=?)
                 AND w.status IN ('pending','active')
               ORDER BY w.created_at DESC LIMIT 10""", (gid,gid)
        ).fetchall()
        result=[]
        for war in wars:
            own_side = "attacker" if war["attacker_guild_id"] == gid else "defender"
            acted = db.execute("SELECT 1 FROM guild_war_actions WHERE war_id=? AND user_id=?",
                               (war["war_id"],int(user_id))).fetchone()
            result.append({
                "id":war["war_id"],"status":war["status"],"territory_id":war["territory_id"],
                "territory_name":next((t["name"] for t in TERRITORIES if t["id"]==war["territory_id"]),war["territory_id"]),
                "attacker_guild_id":war["attacker_guild_id"],"defender_guild_id":war["defender_guild_id"],
                "attacker_name":war["attacker_name"],"defender_name":war["defender_name"],
                "attacker_score":int(war["attacker_score"]),"defender_score":int(war["defender_score"]),
                "ends_at":int(war["ends_at"]),"own_side":own_side,"has_acted":bool(acted),
            })
        season = _season_key(now)
        ranking = db.execute(
            "SELECT s.guild_id,g.name,s.points,s.territory_wins,s.territory_defenses,s.contributions "
            "FROM guild_season_scores s JOIN guilds g ON g.guild_id=s.guild_id "
            "WHERE s.season_key=? ORDER BY s.points DESC,s.updated_at ASC LIMIT 10", (season,)
        ).fetchall()
        my_rank = db.execute(
            "SELECT COUNT(*)+1 AS rank FROM guild_season_scores WHERE season_key=? AND points>(SELECT points FROM guild_season_scores WHERE season_key=? AND guild_id=?)",
            (season,season,gid)
        ).fetchone()["rank"] if db.execute("SELECT 1 FROM guild_season_scores WHERE season_key=? AND guild_id=?", (season,gid)).fetchone() else None
        owned_count = db.execute("SELECT COUNT(*) AS n FROM guild_territories WHERE owner_guild_id=?", (gid,)).fetchone()["n"]
        db.commit()
        latest_reward = db.execute(
            "SELECT season_key,rank,treasury_reward,xp_reward FROM guild_season_rewards "
            "WHERE guild_id=? ORDER BY season_key DESC LIMIT 1", (gid,)
        ).fetchone()
        bonus_percent = min(10, int(owned_count) * 2)
        db.commit()
        return {"territories":_territory_rows(db),"wars":result,"guild_id":gid,
                "season":{"key":season,"ranking":[dict(row) for row in ranking],"my_rank":my_rank},
                "season_reward":dict(latest_reward) if latest_reward else None,
                "regional_control":{"owned_territories":int(owned_count),
                                    "credits_percent":bonus_percent,"xp_percent":bonus_percent}}
    finally:
        db.close()


def war_action(user_id, action, **kwargs):
    if type(user_id) is not int:
        return {"ok":False,"error":"invalid_war_action"}
    db=connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        now=int(time.time())
        _expire_pending(db, now)
        member=db.execute("SELECT guild_id,role FROM guild_members WHERE user_id=?"+(" FOR UPDATE" if __import__("database").DATABASE_URL else ""),(user_id,)).fetchone()
        if not member:
            db.rollback()
            return {"ok":False,"error":"not_in_guild"}
        gid=member["guild_id"]
        if action=="declare":
            if member["role"] not in ("leader","officer"):
                db.rollback()
                return {"ok":False,"error":"war_leader_only"}
            target=kwargs.get("target_guild_id")
            territory_id=kwargs.get("territory_id")
            if not isinstance(target,str) or not isinstance(territory_id,str) or target==gid or territory_id not in {t["id"] for t in TERRITORIES}:
                db.rollback()
                return {"ok":False,"error":"invalid_war_target"}
            enemy=db.execute("SELECT guild_id FROM guilds WHERE guild_id=?",(target,)).fetchone()
            territory=db.execute("SELECT owner_guild_id FROM guild_territories WHERE territory_id=?"+(" FOR UPDATE" if __import__("database").DATABASE_URL else ""),(territory_id,)).fetchone()
            if not enemy or not territory or territory["owner_guild_id"] not in (None,target):
                db.rollback()
                return {"ok":False,"error":"territory_not_available"}
            _expire_pending(db, now)
            active=db.execute("SELECT 1 FROM guild_wars WHERE territory_id=? AND status IN ('pending','active')",(territory_id,)).fetchone()
            if active:
                db.rollback()
                return {"ok":False,"error":"territory_under_siege"}
            war_id=uuid.uuid4().hex
            db.execute("INSERT INTO guild_wars(war_id,territory_id,attacker_guild_id,defender_guild_id,status,attacker_score,defender_score,created_at,ends_at,updated_at) VALUES(?,?,?,?,'pending',0,0,?,?,?)",
                       (war_id,territory_id,gid,target,now,now+WAR_DURATION,now))
            db.commit()
            return {"ok":True,"war_id":war_id,"status":"pending"}
        war_id=kwargs.get("war_id")
        if not isinstance(war_id,str) or len(war_id)!=32:
            db.rollback()
            return {"ok":False,"error":"invalid_war_action"}
        war=db.execute("SELECT * FROM guild_wars WHERE war_id=?"+(" FOR UPDATE" if __import__("database").DATABASE_URL else ""),(war_id,)).fetchone()
        if not war:
            db.rollback()
            return {"ok":False,"error":"war_not_found"}
        if gid not in (war["attacker_guild_id"],war["defender_guild_id"]):
            db.rollback()
            return {"ok":False,"error":"not_war_participant"}
        if action in ("accept","decline"):
            if gid!=war["defender_guild_id"] or war["status"]!="pending" or member["role"] not in ("leader","officer"):
                # Keep the expiry transition committed when the response arrives too late.
                if war["status"]=="expired":
                    db.commit()
                else:
                    db.rollback()
                return {"ok":False,"error":"war_response_unavailable"}
            if action=="decline":
                db.execute("UPDATE guild_wars SET status='declined',updated_at=? WHERE war_id=?",(now,war_id))
                db.commit()
                return {"ok":True,"status":"declined"}
            db.execute("UPDATE guild_wars SET status='active',ends_at=?,updated_at=? WHERE war_id=?",
                       (now+WAR_DURATION,now,war_id))
            db.commit()
            return {"ok":True,"status":"active","ends_at":now+WAR_DURATION}
        if action=="attack":
            if war["status"]!="active":
                db.rollback()
                return {"ok":False,"error":"war_not_active"}
            if int(war["ends_at"])<=now:
                _finish_expired(db,war,now)
                db.commit()
                return {"ok":False,"error":"war_expired"}
            if db.execute("SELECT 1 FROM guild_war_actions WHERE war_id=? AND user_id=?",(war_id,user_id)).fetchone():
                db.rollback()
                return {"ok":False,"error":"war_action_used"}
            player=db.execute("SELECT level,damage,armor FROM players WHERE id=?",(user_id,)).fetchone()
            if not player:
                db.rollback()
                return {"ok":False,"error":"player_not_found"}
            score=max(1,int(player["damage"] or 1)*2+int(player["armor"] or 0)+int(player["level"] or 1)*3)
            side="attacker" if gid==war["attacker_guild_id"] else "defender"
            db.execute(f"UPDATE guild_wars SET {side}_score={side}_score+?,updated_at=? WHERE war_id=?",(score,now,war_id))
            db.execute("INSERT INTO guild_war_actions(war_id,user_id,guild_id,score,acted_at) VALUES(?,?,?,?,?)",
                       (war_id,user_id,gid,score,now))
            _add_season_score(db, gid, max(1, score // 10), now, "contributions")
            db.commit()
            return {"ok":True,"score_added":score,"side":side}
        db.rollback()
        return {"ok":False,"error":"invalid_war_action"}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
