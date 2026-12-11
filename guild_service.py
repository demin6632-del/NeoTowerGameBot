"""Guild membership, guild board, and player-to-player item trading."""
import re
import time
import uuid

from database import connect, get_player
from inventory import ITEMS


def _lock_clause():
    return " FOR UPDATE" if __import__("database").DATABASE_URL else ""


GUILD_UPGRADE_CATALOG = {
    "arsenal": {
        "name": "Боевой арсенал",
        "description": "Увеличивает урон участников в совместном бою на 5% за ранг.",
        "effect": "Урон в совместном бою +5% за ранг",
        "costs": [500, 1000, 2000],
        "required_levels": [2, 4, 6],
    },
    "bounty": {
        "name": "Контрактная палата",
        "description": "Увеличивает кредитную награду за победу над боссом гильдии на 5% за ранг.",
        "effect": "Кредиты за победу +5% за ранг",
        "costs": [500, 1000, 2000],
        "required_levels": [2, 4, 6],
    },
    "lore": {
        "name": "Архив древних знаний",
        "description": "Увеличивает опыт за победу над боссом гильдии на 5% за ранг.",
        "effect": "Опыт за победу +5% за ранг",
        "costs": [500, 1000, 2000],
        "required_levels": [2, 4, 6],
    },
}


GUILD_CONTRACT_CATALOG = {
    "provisions": {
        "name": "Снабжение оплота",
        "description": "Внесите в общую казну 1 000 кредитов. Взносы всех участников суммируются.",
        "goal": 1000, "unit": "кредитов",
        "reward_treasury": 250, "reward_xp": 200,
        "reward_text": "+250 в казну · +200 опыта гильдии",
    },
    "guardian": {
        "name": "Падение хранителя",
        "description": "Победите босса в совместном испытании гильдии хотя бы один раз.",
        "goal": 1, "unit": "побед",
        "reward_treasury": 500, "reward_xp": 300,
        "reward_text": "+500 в казну · +300 опыта гильдии",
    },
}


def _guild_contract_period():
    return time.strftime("%G-W%V", time.gmtime())


def _ensure_guild_contracts(db, guild_id):
    period = _guild_contract_period()
    for contract_id in GUILD_CONTRACT_CATALOG:
        db.execute(
            "INSERT INTO guild_contracts(guild_id,contract_id,period_key,progress,completed_at) "
            "VALUES(?,?,?,0,NULL) ON CONFLICT(guild_id,contract_id,period_key) DO NOTHING",
            (guild_id, contract_id, period),
        )
    return period


def _apply_guild_contract_reward(db, guild_id, xp_reward, treasury_reward):
    guild = db.execute(
        "SELECT level,guild_xp,treasury FROM guilds WHERE guild_id=?" + _lock_clause(),
        (guild_id,),
    ).fetchone()
    if not guild:
        return
    level = int(guild["level"])
    xp = int(guild["guild_xp"]) + int(xp_reward)
    treasury = int(guild["treasury"]) + int(treasury_reward)
    while level < 10 and xp >= level * 500:
        xp -= level * 500
        level += 1
    db.execute(
        "UPDATE guilds SET level=?,guild_xp=?,treasury=? WHERE guild_id=?",
        (level, xp, treasury, guild_id),
    )


def _record_guild_contract_progress(db, guild_id, contract_id, amount):
    definition = GUILD_CONTRACT_CATALOG[contract_id]
    period = _ensure_guild_contracts(db, guild_id)
    row = db.execute(
        "SELECT progress,completed_at FROM guild_contracts "
        "WHERE guild_id=? AND contract_id=? AND period_key=?" + _lock_clause(),
        (guild_id, contract_id, period),
    ).fetchone()
    if not row or row["completed_at"] is not None:
        return False
    progress = min(int(definition["goal"]), int(row["progress"]) + int(amount))
    completed_at = int(time.time()) if progress >= int(definition["goal"]) else None
    db.execute(
        "UPDATE guild_contracts SET progress=?,completed_at=? "
        "WHERE guild_id=? AND contract_id=? AND period_key=?",
        (progress, completed_at, guild_id, contract_id, period),
    )
    if completed_at is not None:
        _apply_guild_contract_reward(
            db, guild_id, definition["reward_xp"], definition["reward_treasury"]
        )
        return True
    return False


def _guild_contract_state(db, guild_id):
    period = _ensure_guild_contracts(db, guild_id)
    rows = db.execute(
        "SELECT contract_id,progress,completed_at FROM guild_contracts "
        "WHERE guild_id=? AND period_key=?",
        (guild_id, period),
    ).fetchall()
    by_id = {row["contract_id"]: row for row in rows}
    contracts = []
    for contract_id, definition in GUILD_CONTRACT_CATALOG.items():
        row = by_id.get(contract_id)
        progress = min(int(definition["goal"]), int(row["progress"])) if row else 0
        completed = bool(row and row["completed_at"] is not None)
        contracts.append({
            "id": contract_id, "name": definition["name"],
            "description": definition["description"],
            "progress": progress, "goal": int(definition["goal"]),
            "unit": definition["unit"], "completed": completed,
            "reward_treasury": definition["reward_treasury"],
            "reward_xp": definition["reward_xp"],
            "reward_text": definition["reward_text"],
        })
    return {"period": period, "contracts": contracts}


def _guild_upgrade_state(db, guild_id, guild_level, treasury):
    rows = db.execute(
        "SELECT upgrade_id,level FROM guild_upgrades WHERE guild_id=?", (guild_id,)
    ).fetchall()
    ranks = {row["upgrade_id"]: int(row["level"]) for row in rows}
    upgrades = []
    for upgrade_id, definition in GUILD_UPGRADE_CATALOG.items():
        rank = min(3, max(0, ranks.get(upgrade_id, 0)))
        index = rank
        cost = definition["costs"][index] if index < 3 else None
        required_level = definition["required_levels"][index] if index < 3 else None
        upgrades.append({
            "id": upgrade_id, "name": definition["name"],
            "description": definition["description"], "effect": definition["effect"],
            "level": rank, "max_level": 3, "next_cost": cost,
            "required_guild_level": required_level,
            "maxed": rank >= 3,
            "unlocked": rank >= 3 or int(guild_level) >= required_level,
            "can_purchase": rank < 3 and int(guild_level) >= required_level and int(treasury) >= cost,
        })
    return upgrades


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
        guild_level = int(guild["level"])
        treasury = int(guild["treasury"])
        contract_state = _guild_contract_state(db, membership["guild_id"])
        db.commit()
        return {
            "guild": {"id": guild["guild_id"], "name": guild["name"],
                      "role": membership["role"], "leader_id": guild["leader_id"],
                      "level": guild_level, "guild_xp": int(guild["guild_xp"]),
                      "treasury": treasury,
                      "next_level_xp": guild_level * 500,
                      "upgrades": _guild_upgrade_state(db, guild["guild_id"], guild_level, treasury),
                      "contracts": contract_state["contracts"],
                      "contract_period": contract_state["period"]},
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
        from guild_expedition_service import remove_expedition_participant
        remove_expedition_participant(db, member["guild_id"], user_id)
        # Remove a departing guild member from any unfinished cooperative battle.
        # Keep the turn pointer aligned so the remaining party cannot become stuck.
        coop = db.execute(
            "SELECT battle_id,participants,status FROM coop_battles "
            "WHERE guild_id=? AND status IN ('recruiting','active') ORDER BY updated_at DESC LIMIT 1" + _lock_clause(),
            (member["guild_id"],),
        ).fetchone()
        if coop:
            import json
            state = json.loads(coop["participants"] or "{}")
            ids = [int(value) for value in state.get("ids", [])]
            if int(user_id) in ids:
                removed_index = ids.index(int(user_id))
                old_turn = int(state.get("turn", 0)) % len(ids) if ids else 0
                ids.pop(removed_index)
                if ids:
                    if removed_index < old_turn:
                        old_turn -= 1
                    state["turn"] = old_turn % len(ids)
                    new_status = coop["status"]
                else:
                    state["turn"] = 0
                    new_status = "abandoned"
                state["ids"] = ids
                db.execute(
                    "UPDATE coop_battles SET participants=?,status=?,updated_at=? WHERE battle_id=?",
                    (json.dumps(state, separators=(",", ":")), new_status, int(time.time()), coop["battle_id"]),
                )

        count = db.execute("SELECT COUNT(*) AS count FROM guild_members WHERE guild_id=?", (member["guild_id"],)).fetchone()["count"]
        if member["role"] == "leader" and int(count) > 1:
            successor = db.execute(
                "SELECT user_id FROM guild_members WHERE guild_id=? AND user_id<>? ORDER BY joined_at,user_id LIMIT 1" + _lock_clause(),
                (member["guild_id"], user_id),
            ).fetchone()
            if successor:
                db.execute("UPDATE guild_members SET role='leader' WHERE user_id=?", (successor["user_id"],))
                db.execute("UPDATE guilds SET leader_id=? WHERE guild_id=?", (successor["user_id"], member["guild_id"]))
        db.execute("DELETE FROM guild_members WHERE user_id=?", (user_id,))
        if member["role"] == "leader" and int(count) == 1:
            db.execute("DELETE FROM guild_upgrades WHERE guild_id=?", (member["guild_id"],))
            db.execute("DELETE FROM guild_contracts WHERE guild_id=?", (member["guild_id"],))
            db.execute("DELETE FROM guild_expeditions WHERE guild_id=?", (member["guild_id"],))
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


def trade_offers(user_id=None):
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
            "can_cancel": user_id is not None and int(row["seller_id"]) == int(user_id),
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
        existing = db.execute(
            "SELECT offer_id FROM trade_offers WHERE seller_id=? AND item_id=? AND status='open' LIMIT 1",
            (user_id, item_id),
        ).fetchone()
        if existing:
            db.rollback()
            return {"ok": False, "error": "trade_offer_exists"}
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


def cancel_trade_offer(user_id, offer_id):
    offer_id = (offer_id or "").strip().upper()
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        offer = db.execute(
            "SELECT seller_id,status FROM trade_offers WHERE offer_id=?" + _lock_clause(),
            (offer_id,),
        ).fetchone()
        if not offer or offer["status"] != "open":
            db.rollback()
            return {"ok": False, "error": "offer_unavailable"}
        if int(offer["seller_id"]) != int(user_id):
            db.rollback()
            return {"ok": False, "error": "not_offer_owner"}
        db.execute(
            "UPDATE trade_offers SET status='cancelled',updated_at=? WHERE offer_id=? AND status='open'",
            (int(time.time()), offer_id),
        )
        db.commit()
        return {"ok": True, "cancelled": True}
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




def contribute_to_guild(user_id, amount):
    """Convert a voluntary fixed credit donation into guild XP and treasury."""
    if amount not in (50, 100, 250):
        return {"ok": False, "error": "invalid_contribution"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute(
            "SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(),
            (user_id,),
        ).fetchone()
        if not member:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        player = db.execute(
            "SELECT credits FROM players WHERE id=?" + _lock_clause(), (user_id,)
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        if int(player["credits"]) < amount:
            db.rollback()
            return {"ok": False, "error": "insufficient_credits"}
        guild = db.execute(
            "SELECT level,guild_xp,treasury FROM guilds WHERE guild_id=?" + _lock_clause(),
            (member["guild_id"],),
        ).fetchone()
        if not guild:
            db.rollback()
            return {"ok": False, "error": "guild_not_found"}
        level = int(guild["level"])
        xp = int(guild["guild_xp"]) + amount
        treasury = int(guild["treasury"]) + amount
        leveled_up = False
        while level < 10 and xp >= level * 500:
            xp -= level * 500
            level += 1
            leveled_up = True
        db.execute("UPDATE players SET credits=credits-? WHERE id=?", (amount, user_id))
        db.execute(
            "UPDATE guilds SET level=?,guild_xp=?,treasury=? WHERE guild_id=?",
            (level, xp, treasury, member["guild_id"]),
        )
        _record_guild_contract_progress(db, member["guild_id"], "provisions", amount)
        db.commit()
        return {"ok": True, "contributed": amount, "level": level,
                "guild_xp": xp, "treasury": treasury, "leveled_up": leveled_up}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def upgrade_guild(user_id, upgrade_id):
    """Spend shared guild treasury on a permanent cooperative-battle bonus."""
    if not isinstance(upgrade_id, str) or upgrade_id not in GUILD_UPGRADE_CATALOG:
        return {"ok": False, "error": "invalid_guild_upgrade"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute(
            "SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)
        ).fetchone()
        if not member:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        guild = db.execute(
            "SELECT level,treasury FROM guilds WHERE guild_id=?" + _lock_clause(),
            (member["guild_id"],),
        ).fetchone()
        if not guild:
            db.rollback()
            return {"ok": False, "error": "guild_not_found"}
        definition = GUILD_UPGRADE_CATALOG[upgrade_id]
        current = db.execute(
            "SELECT level FROM guild_upgrades WHERE guild_id=? AND upgrade_id=?" + _lock_clause(),
            (member["guild_id"], upgrade_id),
        ).fetchone()
        rank = int(current["level"]) if current else 0
        if rank >= 3:
            db.rollback()
            return {"ok": False, "error": "guild_upgrade_maxed"}
        required_level = definition["required_levels"][rank]
        if int(guild["level"]) < required_level:
            db.rollback()
            return {"ok": False, "error": "guild_upgrade_level_required", "required_level": required_level}
        cost = definition["costs"][rank]
        if int(guild["treasury"]) < cost:
            db.rollback()
            return {"ok": False, "error": "guild_treasury_insufficient", "cost": cost}
        next_rank = rank + 1
        db.execute("UPDATE guilds SET treasury=treasury-? WHERE guild_id=?", (cost, member["guild_id"]))
        db.execute(
            "INSERT INTO guild_upgrades(guild_id,upgrade_id,level,purchased_at) VALUES(?,?,?,?) "
            "ON CONFLICT(guild_id,upgrade_id) DO UPDATE SET level=excluded.level,purchased_at=excluded.purchased_at",
            (member["guild_id"], upgrade_id, next_rank, int(time.time())),
        )
        db.commit()
        return {"ok": True, "upgrade_id": upgrade_id, "level": next_rank,
                "spent": cost, "treasury": int(guild["treasury"]) - cost}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def list_guilds(limit=30):
    """Return a small public directory of guilds that still have room."""
    limit = max(1, min(int(limit), 30))
    db = connect()
    try:
        rows = db.execute(
            """SELECT g.guild_id, g.name, g.created_at,
                      p.name AS leader_name, p.level AS leader_level,
                      (SELECT COUNT(*) FROM guild_members gm
                       WHERE gm.guild_id=g.guild_id) AS member_count
               FROM guilds g
               JOIN players p ON p.id=g.leader_id
               ORDER BY member_count DESC, g.created_at ASC, g.name ASC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        return [
            {**dict(row), "member_count": int(row["member_count"]),
             "leader_level": int(row["leader_level"])}
            for row in rows
        ]
    finally:
        db.close()


def coop_overview(user_id):
    import json
    db = connect()
    try:
        membership = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?", (user_id,)).fetchone()
        if not membership:
            return {"available": False, "battle": None}
        row = db.execute(
            "SELECT * FROM coop_battles WHERE guild_id=? AND status IN ('recruiting','active') ORDER BY updated_at DESC LIMIT 1",
            (membership["guild_id"],),
        ).fetchone()
        if not row:
            return {"available": True, "battle": None}
        state = json.loads(row["participants"] or "{}")
        ids = state.get("ids", [])
        members = db.execute(
            "SELECT id,name,level,hp,damage,armor FROM players WHERE id IN (" +
            ",".join("?" for _ in ids) + ")",
            tuple(ids),
        ).fetchall() if ids else []
        names = {int(member["id"]): member["name"] for member in members}
        return {
            "available": True,
            "battle": {
                "id": row["battle_id"], "floor": row["floor"],
                "enemy_hp": row["enemy_hp"], "max_hp": row["max_hp"],
                "status": row["status"], "is_participant": int(user_id) in [int(value) for value in ids], "participants": [
                    {"id": int(uid), "name": names.get(int(uid), "Путник")} for uid in ids
                ],
                "turn_name": names.get(int(ids[state.get("turn", 0)]), "—") if ids else "—",
                "is_my_turn": bool(ids and int(ids[state.get("turn", 0)]) == int(user_id)),
            },
        }
    finally:
        db.close()


def start_coop_battle(user_id):
    import json
    from tower import TOWER, MAX_FLOOR
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)).fetchone()
        player = db.execute("SELECT floor FROM players WHERE id=?", (user_id,)).fetchone()
        if not member or not player:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        db.execute("SELECT guild_id FROM guilds WHERE guild_id=?" + _lock_clause(), (member["guild_id"],)).fetchone()
        active = db.execute("SELECT battle_id FROM coop_battles WHERE guild_id=? AND status IN ('recruiting','active')",
                            (member["guild_id"],)).fetchone()
        if active:
            db.rollback()
            return {"ok": False, "error": "coop_battle_exists"}
        floor = max(1, min(int(player["floor"]), MAX_FLOOR))
        max_hp = int(TOWER[floor]["hp"] * 3)
        battle_id = uuid.uuid4().hex
        state = json.dumps({"ids": [int(user_id)], "turn": 0}, separators=(",", ":"))
        db.execute(
            "INSERT INTO coop_battles(battle_id,guild_id,floor,enemy_hp,max_hp,status,participants,updated_at) VALUES(?,?,?,?,?,'recruiting',?,?)",
            (battle_id, member["guild_id"], floor, max_hp, max_hp, state, int(time.time())),
        )
        db.commit()
        return {"ok": True, "battle_id": battle_id}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def join_coop_battle(user_id):
    import json
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)).fetchone()
        if not member:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        row = db.execute(
            "SELECT * FROM coop_battles WHERE guild_id=? AND status='recruiting' ORDER BY updated_at DESC LIMIT 1" + _lock_clause(),
            (member["guild_id"],),
        ).fetchone()
        if not row:
            db.rollback()
            return {"ok": False, "error": "coop_battle_not_found"}
        state = json.loads(row["participants"] or "{}")
        ids = [int(value) for value in state.get("ids", [])]
        if int(user_id) in ids:
            db.rollback()
            return {"ok": False, "error": "already_joined"}
        if len(ids) >= 4:
            db.rollback()
            return {"ok": False, "error": "coop_party_full"}
        ids.append(int(user_id))
        state["ids"] = ids
        db.execute("UPDATE coop_battles SET participants=?,status=?,updated_at=? WHERE battle_id=?",
                   (json.dumps(state, separators=(",", ":")), "active" if len(ids) >= 2 else "recruiting",
                    int(time.time()), row["battle_id"]))
        db.commit()
        return {"ok": True, "started": len(ids) >= 2}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def attack_coop_battle(user_id):
    import json
    from inventory import ITEMS
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        member = db.execute("SELECT guild_id FROM guild_members WHERE user_id=?" + _lock_clause(), (user_id,)).fetchone()
        if not member:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        row = db.execute(
            "SELECT * FROM coop_battles WHERE guild_id=? AND status='active' ORDER BY updated_at DESC LIMIT 1" + _lock_clause(),
            (member["guild_id"],),
        ).fetchone()
        if not row:
            db.rollback()
            return {"ok": False, "error": "coop_battle_not_active"}
        state = json.loads(row["participants"] or "{}")
        ids = [int(value) for value in state.get("ids", [])]
        if not ids:
            db.rollback()
            return {"ok": False, "error": "coop_party_empty"}
        turn = int(state.get("turn", 0)) % len(ids)
        if ids[turn] != int(user_id):
            db.rollback()
            return {"ok": False, "error": "not_your_coop_turn"}
        player = db.execute("SELECT damage,equipment FROM players WHERE id=?" + _lock_clause(), (user_id,)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        bonus = sum(ITEMS.get(item, {}).get("damage", 0)
                    for item in (player["equipment"] or "").split(","))
        damage = max(1, int(player["damage"]) + bonus)
        arsenal = db.execute(
            "SELECT gu.level FROM guild_upgrades gu WHERE gu.guild_id=? AND gu.upgrade_id='arsenal'",
            (member["guild_id"],),
        ).fetchone()
        arsenal_rank = min(3, int(arsenal["level"])) if arsenal else 0
        damage = max(1, damage * (100 + 5 * arsenal_rank) // 100)
        enemy_hp = max(0, int(row["enemy_hp"]) - damage)
        state["turn"] = (turn + 1) % len(ids)
        now = int(time.time())
        if enemy_hp <= 0:
            from tower import TOWER
            floor = int(row["floor"])
            xp_reward = 200 + floor * 50
            credit_reward = int(TOWER[floor].get("reward", 100)) * 2
            reward_rows = db.execute(
                "SELECT upgrade_id,level FROM guild_upgrades WHERE guild_id=?", (member["guild_id"],)
            ).fetchall()
            reward_ranks = {item["upgrade_id"]: min(3, int(item["level"])) for item in reward_rows}
            xp_reward = xp_reward * (100 + 5 * reward_ranks.get("lore", 0)) // 100
            credit_reward = credit_reward * (100 + 5 * reward_ranks.get("bounty", 0)) // 100
            for participant_id in ids:
                participant = db.execute(
                    "SELECT xp,level,hp,damage,armor,credits FROM players WHERE id=?" + _lock_clause(),
                    (participant_id,),
                ).fetchone()
                if not participant:
                    continue
                new_xp = int(participant["xp"]) + xp_reward
                new_level = max(1, 1 + new_xp // 500)
                levels = max(0, new_level - int(participant["level"]))
                db.execute(
                    "UPDATE players SET xp=?,level=?,credits=credits+?,hp=hp+?,damage=damage+?,armor=armor+? WHERE id=?",
                    (new_xp, new_level, credit_reward, 20 * levels, 5 * levels, 3 * levels, participant_id),
                )
            db.execute("UPDATE coop_battles SET enemy_hp=0,status='won',participants=?,updated_at=? WHERE battle_id=?",
                       (json.dumps(state, separators=(",", ":")), now, row["battle_id"]))
            _record_guild_contract_progress(db, member["guild_id"], "guardian", 1)
            outcome = "victory"
        else:
            db.execute("UPDATE coop_battles SET enemy_hp=?,participants=?,updated_at=? WHERE battle_id=?",
                       (enemy_hp, json.dumps(state, separators=(",", ":")), now, row["battle_id"]))
            outcome = "active"
        db.commit()
        return {"ok": True, "outcome": outcome, "damage": damage, "enemy_hp": enemy_hp,
                "max_hp": int(row["max_hp"]), "floor": int(row["floor"])}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def manage_guild_member(actor_id, target_id, action):
    """Apply guild role changes or remove a member with strict role hierarchy."""
    if type(target_id) is not int or target_id <= 0 or action not in ("promote", "demote", "remove"):
        return {"ok": False, "error": "invalid_guild_member_action"}
    if int(actor_id) == target_id:
        return {"ok": False, "error": "cannot_manage_self"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        # Lock both membership rows in a deterministic order. Opposing
        # leader/officer actions must not acquire the same pair in reverse order.
        member_ids = sorted((int(actor_id), target_id))
        marks = ",".join("?" for _ in member_ids)
        locked_members = db.execute(
            "SELECT user_id,guild_id,role FROM guild_members "
            f"WHERE user_id IN ({marks}) ORDER BY user_id" + _lock_clause(),
            tuple(member_ids),
        ).fetchall()
        members_by_id = {int(row["user_id"]): row for row in locked_members}
        actor = members_by_id.get(int(actor_id))
        target = members_by_id.get(target_id)
        if not actor:
            db.rollback()
            return {"ok": False, "error": "not_in_guild"}
        if not target or target["guild_id"] != actor["guild_id"]:
            db.rollback()
            return {"ok": False, "error": "guild_member_not_found"}
        actor_role = actor["role"]
        target_role = target["role"]
        if target_role == "leader":
            db.rollback()
            return {"ok": False, "error": "cannot_manage_leader"}
        if action in ("promote", "demote"):
            if actor_role != "leader":
                db.rollback()
                return {"ok": False, "error": "leader_only"}
            if action == "promote":
                if target_role == "officer":
                    db.rollback()
                    return {"ok": False, "error": "already_officer"}
                db.execute(
                    "UPDATE guild_members SET role='officer' WHERE user_id=? AND guild_id=?",
                    (target_id, actor["guild_id"]),
                )
            else:
                if target_role != "officer":
                    db.rollback()
                    return {"ok": False, "error": "not_officer"}
                db.execute(
                    "UPDATE guild_members SET role='member' WHERE user_id=? AND guild_id=?",
                    (target_id, actor["guild_id"]),
                )
        elif action == "remove":
            if actor_role not in ("leader", "officer"):
                db.rollback()
                return {"ok": False, "error": "insufficient_guild_permissions"}
            if actor_role == "officer" and target_role != "member":
                db.rollback()
                return {"ok": False, "error": "insufficient_guild_permissions"}
            from guild_expedition_service import remove_expedition_participant
            remove_expedition_participant(db, actor["guild_id"], target_id)
            # Keep an unfinished cooperative battle's turn order consistent.
            coop = db.execute(
                "SELECT battle_id,participants,status FROM coop_battles "
                "WHERE guild_id=? AND status IN ('recruiting','active') ORDER BY updated_at DESC LIMIT 1" + _lock_clause(),
                (actor["guild_id"],),
            ).fetchone()
            if coop:
                import json
                state = json.loads(coop["participants"] or "{}")
                ids = [int(value) for value in state.get("ids", [])]
                if target_id in ids:
                    removed_index = ids.index(target_id)
                    old_turn = int(state.get("turn", 0)) % len(ids) if ids else 0
                    ids.pop(removed_index)
                    if ids:
                        if removed_index < old_turn:
                            old_turn -= 1
                        state["turn"] = old_turn % len(ids)
                        status = coop["status"]
                    else:
                        state["turn"] = 0
                        status = "abandoned"
                    state["ids"] = ids
                    db.execute(
                        "UPDATE coop_battles SET participants=?,status=?,updated_at=? WHERE battle_id=?",
                        (json.dumps(state, separators=(",", ":")), status, int(time.time()), coop["battle_id"]),
                    )
            db.execute("DELETE FROM guild_members WHERE user_id=? AND guild_id=?", (target_id, actor["guild_id"]))
        db.commit()
        return {"ok": True, "action": action, "target_id": target_id}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
