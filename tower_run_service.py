"""Persistent, server-authoritative room runs for the NEXUS Tower."""

import hashlib
import json
import random
import time
import uuid

from database import connect, DATABASE_URL, get_player, save_battle_session
from tower import MAX_FLOOR
from battle import start_battle
from boss_system import apply_boss_profile

ROOM_TEMPLATES = {
    "battle": ("⚔️ Столкновение", "В проходе обнаружен противник."),
    "fork": ("🧭 Развилка", "Три прохода ведут к разным испытаниям."),
    "event": ("❖ След Бездны", "В комнате обнаружен странный источник энергии."),
    "cache": ("🎁 Тайник", "За осыпавшейся кладкой виден старый тайник."),
    "elite": ("☠️ Элитное испытание", "Из темноты выходит усиленный противник."),
    "trap": ("⚠️ Ловушка", "Пол покрыт трещинами, а из стен выступают шипы."),
    "shrine": ("✧ Святилище", "Древний алтарь всё ещё хранит остатки силы."),
    "secret": ("🗝️ Скрытая камера", "За треснувшей стеной обнаружен тайный проход. Внутри может ждать редкая добыча или опасность."),
    "boss": ("👑 Страж этажа", "Последний проход охраняет владыка этажа."),
}
ROUTES = {
    "safe": {"label": "Безопасный путь", "room_type": "event"},
    "treasure": {"label": "Путь тайника", "room_type": "cache"},
    "elite": {"label": "Путь испытания", "room_type": "elite"},
}


def _make_rooms(user_id, floor, run_id):
    seed = int(hashlib.sha256(f"{user_id}:{floor}:{run_id}".encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    middle = ["event", "cache", "trap", "shrine"]
    rng.shuffle(middle)
    if rng.random() < min(0.24, 0.12 + floor * 0.003):
        middle[0] = "secret"
    kinds = ["battle", "fork", middle[0], middle[1], "boss"]
    rooms = []
    for index, kind in enumerate(kinds):
        title, description = ROOM_TEMPLATES[kind]
        rooms.append({
            "room_id": f"{run_id}:{index + 1}",
            "index": index + 1,
            "type": kind,
            "title": title,
            "description": description,
            "status": "pending",
        })
    return rooms


def _decode(row):
    if not row:
        return None
    try:
        state = json.loads(row["state"])
    except (TypeError, ValueError):
        return None
    if not isinstance(state, dict):
        return None
    state.update({
        "run_id": row["run_id"],
        "floor": int(row["floor"]),
        "status": row["status"],
        "version": int(row["version"]),
    })
    return state


def get_tower_run(user_id):
    db = connect()
    try:
        row = db.execute(
            "SELECT run_id,floor,state,status,version FROM tower_runs WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        return _decode(row)
    finally:
        db.close()


def _locked_run(db, user_id):
    suffix = " FOR UPDATE" if DATABASE_URL else ""
    row = db.execute(
        "SELECT run_id,floor,state,status,version FROM tower_runs WHERE user_id=?" + suffix,
        (int(user_id),),
    ).fetchone()
    return _decode(row)


def _save_locked(db, user_id, run):
    payload = json.dumps(
        {key: value for key, value in run.items() if key not in {"status", "version"}},
        ensure_ascii=False, separators=(",", ":"),
    )
    db.execute(
        """UPDATE tower_runs SET state=?,status=?,version=version+1,updated_at=?
           WHERE user_id=? AND run_id=?""",
        (payload, run["status"], int(time.time()), int(user_id), run["run_id"]),
    )
    run["version"] += 1


def start_tower_run(user_id, floor):
    """Resume an active run or create one; never replaces an unfinished run."""
    floor = max(1, min(int(floor), MAX_FLOOR))
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        current = _locked_run(db, user_id)
        if current and current["status"] == "active":
            db.commit()
            return {"ok": True, "resumed": True, "run": current}
        if current and current["status"] == "completed" and floor <= current["floor"]:
            db.commit()
            return {"ok": False, "error": "floor_not_unlocked"}
        run_id = uuid.uuid4().hex
        state = {
            "run_id": run_id,
            "floor": floor,
            "room_index": 0,
            "rooms": _make_rooms(user_id, floor, run_id),
            "route": None,
            "completed_rooms": [],
            "claimed_room_rewards": [],
            "effects": [],
            "created_at": int(time.time()),
            "status": "active",
            "version": 1,
        }
        payload = json.dumps(
            {key: value for key, value in state.items() if key not in {"status", "version"}},
            ensure_ascii=False, separators=(",", ":"),
        )
        db.execute(
            """INSERT INTO tower_runs(user_id,run_id,floor,state,status,version,updated_at)
               VALUES(?,?,?,?,'active',1,?)
               ON CONFLICT(user_id) DO UPDATE SET
                 run_id=excluded.run_id,floor=excluded.floor,state=excluded.state,
                 status='active',version=tower_runs.version+1,updated_at=excluded.updated_at""",
            (int(user_id), run_id, floor, payload, int(time.time())),
        )
        db.commit()
        return {"ok": True, "resumed": False, "run": state}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def choose_tower_route(user_id, route):
    if route not in ROUTES:
        return {"ok": False, "error": "invalid_route"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        run = _locked_run(db, user_id)
        if not run or run["status"] != "active":
            db.rollback()
            return {"ok": False, "error": "no_active_run"}
        room = run["rooms"][run["room_index"]]
        if room["type"] != "fork" or room["status"] != "pending":
            db.rollback()
            return {"ok": False, "error": "route_not_available"}
        selected = ROUTES[route]
        room["status"] = "completed"
        room["choice"] = route
        run["route"] = route
        run["completed_rooms"].append(room["room_id"])
        next_room = run["rooms"][run["room_index"] + 1]
        next_room["type"] = selected["room_type"]
        next_room["title"], next_room["description"] = ROOM_TEMPLATES[selected["room_type"]]
        run["room_index"] += 1
        _save_locked(db, user_id, run)
        db.commit()
        return {"ok": True, "run": run, "choice": selected}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def resolve_tower_room(user_id, action):
    """Resolve a non-combat room exactly once and move the run forward."""
    action_types = {
        "investigate": "event",
        "open": "cache",
        "pray": "shrine",
        "disarm": "trap",
    }
    if action not in action_types:
        return {"ok": False, "error": "invalid_room_action"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        run = _locked_run(db, user_id)
        if not run or run["status"] != "active":
            db.rollback()
            return {"ok": False, "error": "no_active_run"}
        room = run["rooms"][run["room_index"]]
        if room["type"] != action_types[action] or room["status"] != "pending":
            db.rollback()
            return {"ok": False, "error": "room_action_unavailable"}
        room["status"] = "completed"
        room["action"] = action
        room["reward_key"] = f"tower-room:{run['run_id']}:{room['room_id']}"
        run["completed_rooms"].append(room["room_id"])
        run["room_index"] += 1
        _save_locked(db, user_id, run)
        db.commit()
        return {"ok": True, "run": run, "room": room}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()



def resolve_tower_room_effect(user_id, action):
    """Apply a non-combat room effect and advance it in one database transaction."""
    action_types = {"investigate": "event", "open": "cache", "pray": "shrine", "disarm": "trap", "search": "secret"}
    if action not in action_types:
        return {"ok": False, "error": "invalid_room_action"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        run = _locked_run(db, user_id)
        if not run or run["status"] != "active":
            db.rollback()
            return {"ok": False, "error": "no_active_run"}
        room = current_tower_room(run)
        if not room or room["type"] != action_types[action] or room["status"] != "pending":
            db.rollback()
            return {"ok": False, "error": "room_action_unavailable"}
        player = db.execute(
            "SELECT hp,current_hp FROM players WHERE id=?" + (" FOR UPDATE" if DATABASE_URL else ""),
            (int(user_id),),
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        maximum = max(1, int(player["hp"] or 1))
        current = max(0, min(int(player["current_hp"] or 0), maximum))
        floor = max(1, int(run["floor"]))
        effect = {"kind": "none", "amount": 0}
        if action == "pray":
            amount = min(maximum - current, max(20, int(maximum * 0.25) + floor * 2))
            current += amount
            effect = {"kind": "healing", "amount": amount}
            db.execute("UPDATE players SET current_hp=? WHERE id=?", (current, int(user_id)))
        elif action == "disarm":
            amount = min(max(0, current - 1), 8 + floor * 2)
            current -= amount
            effect = {"kind": "trap_damage", "amount": amount}
            db.execute("UPDATE players SET current_hp=? WHERE id=?", (current, int(user_id)))
        elif action == "investigate":
            amount = max(3, floor * 2)
            run.setdefault("effects", []).append(
                {"kind": "attack_bonus", "amount": amount, "source_room": room["room_id"]}
            )
            effect = {"kind": "attack_bonus", "amount": amount}
        elif action == "search":
            effect = {"kind": "secret_discovered", "amount": 1}
        room["status"] = "completed"
        room["action"] = action
        room["effect"] = effect
        room["reward_key"] = f"tower-room:{run['run_id']}:{room['room_id']}"
        run.setdefault("completed_rooms", []).append(room["room_id"])
        run["room_index"] += 1
        _save_locked(db, user_id, run)
        db.commit()
        return {"ok": True, "run": run, "room": room, "effect": effect, "current_hp": current}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def current_tower_room(run):
    if not run or run.get("status") != "active":
        return None
    index = int(run.get("room_index", 0))
    rooms = run.get("rooms", [])
    return rooms[index] if 0 <= index < len(rooms) else None


def format_tower_run(run):
    if not run:
        return "🏰 Башня\n\nАктивного забега нет. Начни новое прохождение."
    room = current_tower_room(run)
    lines = [
        f"🏰 ЭТАЖ {run['floor']} · КОМНАТА {min(run['room_index'] + 1, 5)}/5",
        f"Забег: {run['run_id'][:8]}",
        "",
    ]
    if room:
        lines.extend([room["title"], room["description"]])
        if room["type"] == "fork":
            lines.extend(["", "Выбери маршрут: безопасный, к тайнику или к элитному противнику."])
        elif room["type"] in {"event", "cache", "shrine", "trap", "secret"}:
            lines.extend(["", "Выполни действие комнаты, чтобы продолжить."])
        elif room["type"] in {"battle", "elite", "boss"}:
            lines.extend(["", "Боевая встреча будет запускаться через общую боевую систему."])
    else:
        lines.extend(["Этаж пройден.", "Ожидается фиксация результата босса."])
    lines.extend(["", f"Пройдено комнат: {len(run.get('completed_rooms', []))}/5"])
    return "\n".join(lines)



def start_tower_room_battle(user_id):
    """Create or resume the battle belonging to the current Tower room."""
    from database import get_battle_session

    run = get_tower_run(user_id)
    room = current_tower_room(run)
    if not run or run.get("status") != "active":
        return {"ok": False, "error": "no_active_run"}
    if not room or room.get("type") not in {"battle", "elite", "boss"} or room.get("status") != "pending":
        return {"ok": False, "error": "room_not_combat"}
    existing = get_battle_session(user_id)
    if existing:
        if existing.get("mode") == "tower_room" and existing.get("tower_run_id") == run["run_id"]:
            return {"ok": True, "resumed": True, "state": existing}
        return {"ok": False, "error": "battle_already_active"}
    player = get_player(user_id)
    if not player:
        return {"ok": False, "error": "player_not_found"}
    state = start_battle(player, int(run["floor"]))
    enemy = state["enemy"]
    scale = 1.0 if room["type"] == "battle" else 1.45 if room["type"] == "elite" else 1.8
    enemy["hp"] = max(1, int(enemy["hp"] * scale))
    enemy["damage"] = max(1, int(enemy["damage"] * (1.0 if room["type"] == "battle" else 1.2 if room["type"] == "elite" else 1.35)))
    enemy["reward"] = max(1, int(enemy.get("reward", 100) * scale))
    if room["type"] == "elite":
        enemy["name"] = "☠️ Элитный " + enemy["name"]
        enemy["boss"] = False
    elif room["type"] == "boss":
        enemy["name"] = "👑 Страж этажа · " + enemy["name"]
        enemy["boss"] = True
        enemy["special"] = enemy.get("special") or "Удар Стража"
        enemy["special_multiplier"] = max(1.5, float(enemy.get("special_multiplier", 1.5)))
        apply_boss_profile(enemy, int(run["floor"]))
        state["boss_phase"] = 1
    state["enemy_hp"] = enemy["hp"]
    state["floor"] = int(run["floor"])
    state["mode"] = "tower_room"
    state["tower_run_id"] = run["run_id"]
    state["tower_room_id"] = room["room_id"]
    state["tower_room_type"] = room["type"]
    pending_attack = next((effect for effect in run.get("effects", []) if effect.get("kind") == "attack_bonus"), None)
    if pending_attack:
        state["tower_attack_bonus"] = max(0, int(pending_attack.get("amount", 0)))
    state["battle_id"] = uuid.uuid4().hex
    state["log"] = [f"🏰 {room['title']}: {enemy['name']} вступает в бой."]
    if pending_attack:
        state["log"].append(f"❖ Эхо Бездны усиливает атаку на {state['tower_attack_bonus']}.")
    save_battle_session(user_id, state)
    return {"ok": True, "resumed": False, "state": state, "room": room}


def complete_tower_combat_room(user_id, run_id, room_id):
    """Advance exactly the defeated combat room; boss victory completes the floor."""
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        run = _locked_run(db, user_id)
        if not run or run.get("run_id") != run_id or run.get("status") != "active":
            db.rollback()
            return {"ok": False, "error": "run_not_active"}
        room = current_tower_room(run)
        if not room or room.get("room_id") != room_id or room.get("type") not in {"battle", "elite", "boss"}:
            db.rollback()
            return {"ok": False, "error": "room_mismatch"}
        if room.get("status") != "pending":
            db.rollback()
            return {"ok": False, "error": "room_already_resolved"}
        room["status"] = "completed"
        room["reward_key"] = f"tower-room:{run_id}:{room_id}"
        run["effects"] = [effect for effect in run.get("effects", []) if effect.get("kind") != "attack_bonus"]
        run["completed_rooms"].append(room_id)
        run["claimed_room_rewards"].append(room["reward_key"])
        run["room_index"] += 1
        floor_completed = room["type"] == "boss"
        if floor_completed:
            run["status"] = "completed"
            db.execute(
                "UPDATE players SET floor=CASE WHEN floor < ? THEN ? ELSE floor END, tower_cleared=CASE WHEN ? >= ? THEN 1 ELSE tower_cleared END WHERE id=?",
                (int(run["floor"]) + 1, int(run["floor"]) + 1, int(run["floor"]), MAX_FLOOR, int(user_id)),
            )
        _save_locked(db, user_id, run)
        db.commit()
        return {"ok": True, "run": run, "room": room, "floor_completed": floor_completed}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def tower_room_loot(run, room, action):
    """Deterministic, floor-scaled loot for a resolved non-combat Tower room."""
    seed = int(hashlib.sha256(
        f"tower-loot:{run['run_id']}:{room['room_id']}:{action}".encode()
    ).hexdigest()[:16], 16)
    rng = random.Random(seed)
    floor = max(1, int(run.get("floor", 1)))
    pools = {
        "event": [("scrap_metal", 42), ("beast_hide", 25), ("health_potion", 15), ("minor_healing_draught", 8), ("iron_ore", 6), ("dark_wood", 4)],
        "cache": [("scrap_metal", 18), ("beast_hide", 20), ("abyss_crystal", 14),
                  ("health_potion", 18), ("greater_health_potion", 8), ("iron_ore", 8),
                  ("arcane_dust", 6), ("ancient_key", 4), ("sealed_treasure_map", 4)],
        "shrine": [("health_potion", 42), ("minor_healing_draught", 18), ("abyss_crystal", 10), ("beast_hide", 15), ("arcane_dust", 10), ("soul_shard", 5)],
        "trap": [("scrap_metal", 32), ("beast_hide", 25), ("abyss_crystal", 15), ("iron_ore", 12), ("monster_fang", 10), ("arcane_dust", 6)],
        "secret": [("abyss_crystal", 20), ("health_potion", 13), ("greater_health_potion", 8), ("beast_hide", 12), ("scrap_metal", 8), ("soul_shard", 8), ("ancient_key", 7), ("sealed_treasure_map", 6), ("guardian_core", 5), ("blueprint_dragon_fang", 4), ("blueprint_void_reaper", 2), ("blueprint_void_aegis", 2), ("blueprint_abyss_artifact", 3)],
    }
    pool = pools.get(room.get("type"), pools["event"])
    roll = rng.randint(1, sum(weight for _, weight in pool))
    item = pool[-1][0]
    for item_id, weight in pool:
        roll -= weight
        if roll <= 0:
            item = item_id
            break
    if floor >= 5 and item == "scrap_metal" and rng.random() < 0.35:
        item = "beast_hide"
    if floor >= 10 and item == "beast_hide" and rng.random() < 0.25:
        item = "abyss_crystal"
    return item
