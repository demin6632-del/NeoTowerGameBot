"""Repeatable exploration contracts issued by NPCs after their story quest."""

import random

from database import get_player, grant_reward_once, set_story_progress
from world import REGION_RECOMMENDED_LEVELS, region_for_coordinates, region_is_unlocked


NPC_JOBS = {
    "marta": {"name": "Марта", "position": (0, 0), "verb": "разыскать следы каравана"},
    "scout": {"name": "следопыт Рен", "position": (1, 0), "verb": "разведать опасную тропу"},
    "keeper": {"name": "смотритель Эдрик", "position": (0, -1), "verb": "осмотреть забытое место"},
    "mire": {"name": "искательница Иара", "position": (-1, 0), "verb": "отыскать следы пропавшего дозора"},
    "cartographer": {"name": "картограф Севир", "position": (2, 0), "verb": "нанести неизвестную область на карту"},
}


def _active_flag(flags, npc_id):
    prefix = f"endless_job_active:{npc_id}:"
    return next((flag for flag in flags if flag.startswith(prefix)), None)


def parse_active_job(flag):
    if not flag:
        return None
    try:
        _prefix, npc_id, serial, x, y = flag.split(":")
        return {"npc_id": npc_id, "serial": int(serial), "x": int(x), "y": int(y)}
    except (TypeError, ValueError):
        return None


def active_endless_job(flags):
    for npc_id in NPC_JOBS:
        job = parse_active_job(_active_flag(flags, npc_id))
        if job:
            job["npc_name"] = NPC_JOBS[npc_id]["name"]
            return job
    return None


def _next_serial(flags, npc_id):
    prefixes = (f"endless_job_done:{npc_id}:", f"endless_job_abandoned:{npc_id}:")
    serials = []
    for flag in flags:
        for prefix in prefixes:
            if flag.startswith(prefix):
                try:
                    serials.append(int(flag[len(prefix):]))
                except ValueError:
                    pass
                break
    return max(serials, default=0) + 1


def _make_job(user_id, npc_id, serial, flags, level):
    origin_x, origin_y = NPC_JOBS[npc_id]["position"]
    rng = random.Random(f"{int(user_id)}:{npc_id}:{serial}")
    # Pick only a fresh tile in a region already unlocked for this player.
    # The search radius expands with completed contracts and character level.
    radius = min(60, 3 + serial // 2 + max(0, int(level) // 5))
    candidates = []
    for x in range(origin_x - radius, origin_x + radius + 1):
        for y in range(origin_y - radius, origin_y + radius + 1):
            if (x, y) == (origin_x, origin_y):
                continue
            region_id = region_for_coordinates(x, y)["id"]
            if not region_is_unlocked(region_id, flags, current_region="ashen_reach"):
                continue
            if REGION_RECOMMENDED_LEVELS.get(region_id, 1) > int(level) + 2:
                continue
            if f"world_found_{x}_{y}" not in flags:
                candidates.append((x, y))
    if not candidates:
        return None
    x, y = rng.choice(candidates)
    tier = max(1, min(5, 1 + max(0, int(level) - 1) // 10))
    xp = 25 + tier * 8
    credits = 15 + tier * 7
    return {
        "npc_id": npc_id, "serial": serial, "x": x, "y": y,
        "xp": xp, "credits": credits, "tier": tier,
        "active_flag": f"endless_job_active:{npc_id}:{serial}:{x}:{y}",
        "reward_flag": f"endless_job_done:{npc_id}:{serial}",
    }


def handle_endless_job(user_id, npc_id, progress, choice=None):
    """Offer, accept, abandon, or turn in one repeatable NPC exploration contract."""
    if npc_id not in NPC_JOBS:
        return {"ok": False, "error": "invalid_endless_job"}
    flags = [value for value in progress.get("flags", []) if isinstance(value, str)]
    active_flag = _active_flag(flags, npc_id)
    active = parse_active_job(active_flag)
    global_active = active_endless_job(flags)
    if global_active and global_active["npc_id"] != npc_id:
        return {"ok": True, "status": "quest_waiting",
                "message": f"Сначала заверши поручение {global_active['npc_name']}. "
                           f"Цель: {global_active['x']} : {global_active['y']}."}

    if active:
        target_flag = f"world_found_{active['x']}_{active['y']}"
        if target_flag in flags:
            level = int(dict(get_player(user_id) or {}).get("level", 1))
            tier = max(1, min(5, 1 + max(0, level - 1) // 10))
            xp, credits = 25 + tier * 8, 15 + tier * 7
            granted = grant_reward_once(
                user_id, f"endless_job_done:{npc_id}:{active['serial']}",
                xp, credits, remove_flags=[active_flag],
            )
            if not granted:
                return {"ok": True, "status": "quest_done",
                        "message": "Награда за это поручение уже была получена."}
            return {"ok": True, "status": "quest_completed",
                    "message": f"Ты вернулся к {NPC_JOBS[npc_id]['name']} с результатами разведки. Поручение выполнено. Новое поручение можно получить здесь же.",
                    "xp": xp, "credits": credits}

        message = (f"Текущее бесконечное поручение: исследуй координаты "
                   f"{active['x']} : {active['y']} и обыщи местность. "
                   "Затем вернись к заказчику.")
        if choice == "decline":
            flags = [flag for flag in flags if flag != active_flag]
            flags.append(f"endless_job_abandoned:{npc_id}:{active['serial']}")
            set_story_progress(user_id, progress["scene"], flags, progress["completed"])
            return {"ok": True, "status": "quest_declined",
                    "message": "Поручение отменено. Можно получить новое у этого NPC."}
        if choice == "offer":
            return {"ok": True, "status": "quest_offer", "message": message,
                    "choices": [{"id": "continue", "label": "ПРОДОЛЖИТЬ"},
                                {"id": "decline", "label": "ОТМЕНИТЬ"}]}
        return {"ok": True, "status": "quest_waiting", "message": message}

    serial = _next_serial(flags, npc_id)
    level = int((get_player(user_id) or {}).get("level", 1))
    job = _make_job(user_id, npc_id, serial, flags, level)
    if job is None:
        return {"ok": False, "error": "no_unsearched_world_tiles"}
    message = (f"{NPC_JOBS[npc_id]['name'].capitalize()} предлагает бесконечное поручение: "
               f"{NPC_JOBS[npc_id]['verb']}. Найди и обыщи местность по координатам "
               f"{job['x']} : {job['y']}. Награда: {job['xp']} XP и {job['credits']} кредитов. "
               f"Сложность растёт вместе с уровнем.")
    if choice == "decline":
        return {"ok": True, "status": "quest_declined",
                "message": "Ты отказался от поручения. Предложение останется доступно."}
    if choice == "offer":
        return {"ok": True, "status": "quest_offer", "message": message,
                "choices": [{"id": "accept", "label": "ПРИНЯТЬ ПОРУЧЕНИЕ"},
                            {"id": "decline", "label": "ПОЗЖЕ"}]}
    # Telegram's compact NPC callback has no choice payload; preserve its one-tap
    # interaction by accepting the generated contract on that path.
    flags.append(job["active_flag"])
    set_story_progress(user_id, progress["scene"], flags, progress["completed"])
    return {"ok": True, "status": "quest_started",
            "message": message + " Поручение принято."}


def accept_endless_job(user_id, npc_id, progress):
    flags = [value for value in progress.get("flags", []) if isinstance(value, str)]
    if _active_flag(flags, npc_id):
        return {"ok": False, "error": "endless_job_already_active"}
    serial = _next_serial(flags, npc_id)
    level = int((get_player(user_id) or {}).get("level", 1))
    job = _make_job(user_id, npc_id, serial, flags, level)
    if job is None:
        return {"ok": False, "error": "no_unsearched_world_tiles"}
    flags.append(job["active_flag"])
    set_story_progress(user_id, progress["scene"], flags, progress["completed"])
    return {"ok": True, "status": "quest_started",
            "message": f"Поручение принято. Исследуй координаты {job['x']} : {job['y']} и обыщи местность.",
            "xp": 0, "credits": 0}
