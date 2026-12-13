"""Persistent, server-authoritative room runs for the NEXUS Tower."""

import hashlib
import json
import random
import time
import uuid

from database import connect, DATABASE_URL
from tower import MAX_FLOOR

ROOM_TEMPLATES = {
    "battle": ("⚔️ Столкновение", "В проходе обнаружен противник."),
    "fork": ("🧭 Развилка", "Три прохода ведут к разным испытаниям."),
    "event": ("❖ След Бездны", "В комнате обнаружен странный источник энергии."),
    "cache": ("🎁 Тайник", "За осыпавшейся кладкой виден старый тайник."),
    "elite": ("☠️ Элитное испытание", "Из темноты выходит усиленный противник."),
    "trap": ("⚠️ Ловушка", "Пол покрыт трещинами, а из стен выступают шипы."),
    "shrine": ("✧ Святилище", "Древний алтарь всё ещё хранит остатки силы."),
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
        elif room["type"] in {"event", "cache", "shrine", "trap"}:
            lines.extend(["", "Выполни действие комнаты, чтобы продолжить."])
        elif room["type"] in {"battle", "elite", "boss"}:
            lines.extend(["", "Боевая встреча будет запускаться через общую боевую систему."])
    else:
        lines.extend(["Этаж пройден.", "Ожидается фиксация результата босса."])
    lines.extend(["", f"Пройдено комнат: {len(run.get('completed_rooms', []))}/5"])
    return "\n".join(lines)
