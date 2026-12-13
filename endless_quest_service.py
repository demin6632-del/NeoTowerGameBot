"""Repeatable NPC contracts integrated with exploration and world encounters."""

import random

from database import get_player, get_inventory, get_story_progress, grant_reward_once, set_story_progress
from inventory import ITEMS
from world import (
    REGION_RECOMMENDED_LEVELS, coordinate_search_reward,
    region_for_coordinates, region_is_unlocked,
)

NPC_JOBS = {
    "marta": {"name": "Марта", "position": (0, 0), "verb": "разыскать следы каравана"},
    "scout": {"name": "следопыт Рен", "position": (1, 0), "verb": "разведать опасную тропу"},
    "keeper": {"name": "смотритель Эдрик", "position": (0, -1), "verb": "осмотреть забытое место"},
    "mire": {"name": "искательница Иара", "position": (-1, 0), "verb": "отыскать следы пропавшего дозора"},
    "cartographer": {"name": "картограф Севир", "position": (2, 0), "verb": "нанести неизвестную область на карту"},
}
JOB_TYPES = ("explore", "hunt", "gather", "delivery", "patrol", "escort")
JOB_LABELS = {
    "explore": "Разведка",
    "hunt": "Охота",
    "gather": "Сбор припасов",
    "delivery": "Доставка припасов",
    "patrol": "Патруль маршрута",
    "escort": "Сопровождение",
}


def _active_flag(flags, npc_id):
    prefix = f"endless_job_active:{npc_id}:"
    return next((flag for flag in flags if flag.startswith(prefix)), None)


def parse_active_job(flag):
    if not flag:
        return None
    try:
        parts = flag.split(":")
        # Backward compatibility with the first exploration-only contract format.
        if len(parts) == 5:
            _, npc_id, serial, x, y = parts
            return {"npc_id": npc_id, "serial": int(serial), "kind": "explore",
                    "x": int(x), "y": int(y), "targets": [(int(x), int(y))],
                    "item": None, "baseline": 0}
        _, npc_id, serial, kind, x, y, x2, y2, item, baseline = parts
        job = {"npc_id": npc_id, "serial": int(serial), "kind": kind,
               "x": int(x), "y": int(y), "targets": [(int(x), int(y))],
               "item": item or None, "baseline": int(baseline)}
        if kind in {"patrol", "gather"}:
            job["targets"].append((int(x2), int(y2)))
        return job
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


def _candidate_tiles(user_id, origin, serial, flags, level, count=1, only_region=None):
    origin_x, origin_y = origin
    radius = min(60, 3 + serial // 2 + max(0, int(level) // 5))
    candidates = []
    for x in range(origin_x - radius, origin_x + radius + 1):
        for y in range(origin_y - radius, origin_y + radius + 1):
            if (x, y) == origin:
                continue
            region_id = region_for_coordinates(x, y)["id"]
            if only_region and region_id != only_region:
                continue
            if not region_is_unlocked(region_id, flags, current_region="ashen_reach"):
                continue
            if REGION_RECOMMENDED_LEVELS.get(region_id, 1) > int(level) + 2:
                continue
            if f"world_found_{x}_{y}" not in flags:
                candidates.append((x, y))
    rng = random.Random(f"{int(user_id)}:{serial}:{origin_x}:{origin_y}:{int(level)}")
    rng.shuffle(candidates)
    return candidates[:count]


def _make_job(user_id, npc_id, serial, flags, level):
    origin = NPC_JOBS[npc_id]["position"]
    kind = JOB_TYPES[(serial - 1) % len(JOB_TYPES)]
    tier = max(1, min(5, 1 + max(0, int(level) - 1) // 10))
    xp, credits = 25 + tier * 8, 15 + tier * 7
    targets = []
    item = None
    baseline = 0

    if kind in {"explore", "gather", "delivery", "patrol", "escort"}:
        count = 2 if kind in {"gather", "patrol"} else 1
        only_region = region_for_coordinates(*origin)["id"] if kind == "escort" else None
        targets = _candidate_tiles(user_id, origin, serial, flags, level, count, only_region)
        if len(targets) < count:
            return None
    if kind == "delivery":
        x, y = targets[0]
        item = coordinate_search_reward(x, y)["material"]
        baseline = get_inventory(user_id).count(item)
    return {
        "npc_id": npc_id, "serial": serial, "kind": kind,
        "targets": targets, "x": targets[0][0] if targets else origin[0],
        "y": targets[0][1] if targets else origin[1],
        "item": item, "baseline": baseline, "tier": tier,
        "xp": xp, "credits": credits,
    }


def _active_marker(job):
    x, y = job["targets"][0] if job["targets"] else (job["x"], job["y"])
    x2, y2 = job["targets"][1] if len(job["targets"]) > 1 else (x, y)
    return (f"endless_job_active:{job['npc_id']}:{job['serial']}:{job['kind']}:"
            f"{x}:{y}:{x2}:{y2}:{job['item'] or ''}:{job['baseline']}")


def _job_progress(user_id, job, flags):
    if job["kind"] == "explore":
        return sum(f"world_found_{x}_{y}" in flags for x, y in job["targets"]), 1
    if job["kind"] == "escort":
        marker = "endless_escort_arrived:{}:{}".format(job["npc_id"], job["serial"])
        return int(marker in flags), 1
    if job["kind"] in {"patrol", "gather"}:
        return sum(f"world_found_{x}_{y}" in flags for x, y in job["targets"]), len(job["targets"])
    if job["kind"] == "delivery":
        return int(f"world_found_{job['x']}_{job['y']}" in flags), 1
    prefix = f"endless_hunt_progress:{job['npc_id']}:{job['serial']}:"
    return sum(flag.startswith(prefix) for flag in flags), 2


def _job_description(user_id, job, flags):
    kind = job["kind"]
    if kind == "explore":
        return f"Исследуй координаты {job['x']} : {job['y']} и обыщи местность."
    if kind == "hunt":
        current, total = _job_progress(user_id, job, flags)
        return f"Победи двух противников в случайных мировых столкновениях ({current}/{total})."
    if kind == "gather":
        current, total = _job_progress(user_id, job, flags)
        return f"Собери припасы в двух местах: {job['targets'][0][0]} : {job['targets'][0][1]} и {job['targets'][1][0]} : {job['targets'][1][1]} ({current}/{total})."
    if kind == "delivery":
        current, total = _job_progress(user_id, job, flags)
        return f"Найди груз «{ITEMS[job['item']]['name']}» по координатам {job['x']} : {job['y']} и доставь его заказчику ({current}/{total})."
    if kind == "escort":
        current, total = _job_progress(user_id, job, flags)
        return ("Сопроводи выжившего до координат {} : {}. Он следует за тобой "
                "на одну клетку позади; после достижения цели сделай ещё один шаг ({}/{})."
                .format(job["x"], job["y"], current, total))
    current, total = _job_progress(user_id, job, flags)
    x2, y2 = job["targets"][1]
    return (f"Проведи патруль по двум точкам маршрута: {job['targets'][0][0]} : "
            f"{job['targets'][0][1]} и {x2} : {y2} ({current}/{total}).")


def _complete_if_ready(user_id, npc_id, job, active_flag, progress, flags):
    current, total = _job_progress(user_id, job, flags)
    if current < total:
        return None
    remove_flags = [active_flag]
    if job["kind"] == "escort":
        position_prefix = "endless_escort_position:{}:{}:".format(npc_id, job["serial"])
        remove_flags.extend(flag for flag in flags if flag.startswith(position_prefix))
    granted = grant_reward_once(
        user_id, f"endless_job_done:{npc_id}:{job['serial']}",
        job.get("xp", 0), job.get("credits", 0),
        remove_flags=remove_flags,
    )
    if not granted:
        return {"ok": True, "status": "quest_done",
                "message": "Награда за это поручение уже была получена."}
    return {"ok": True, "status": "quest_completed",
            "message": f"Ты вернулся к {NPC_JOBS[npc_id]['name']} с результатами. Поручение «{JOB_LABELS[job['kind']]}» выполнено. Новое поручение можно получить здесь же.",
            "xp": job["xp"], "credits": job["credits"]}


def handle_endless_job(user_id, npc_id, progress, choice=None):
    """Offer, accept, abandon, or turn in one repeatable NPC contract."""
    if npc_id not in NPC_JOBS:
        return {"ok": False, "error": "invalid_endless_job"}
    flags = [value for value in progress.get("flags", []) if isinstance(value, str)]
    active_flag = _active_flag(flags, npc_id)
    active = parse_active_job(active_flag)
    global_active = active_endless_job(flags)
    if global_active and global_active["npc_id"] != npc_id:
        return {"ok": True, "status": "quest_waiting",
                "message": f"Сначала заверши поручение {global_active['npc_name']}."}

    if active:
        # Legacy contracts retain their original exploration objective.
        if active["kind"] == "explore":
            current, total = _job_progress(user_id, active, flags)
            if current >= total:
                level = int(dict(get_player(user_id) or {}).get("level", 1))
                tier = max(1, min(5, 1 + max(0, level - 1) // 10))
                active.update({"xp": 25 + tier * 8, "credits": 15 + tier * 7})
                completed = _complete_if_ready(user_id, npc_id, active, active_flag, progress, flags)
                if completed:
                    return completed
        else:
            level = int(dict(get_player(user_id) or {}).get("level", 1))
            tier = max(1, min(5, 1 + max(0, level - 1) // 10))
            active.update({"xp": 25 + tier * 8, "credits": 15 + tier * 7})
            completed = _complete_if_ready(user_id, npc_id, active, active_flag, progress, flags)
            if completed:
                return completed

        message = _job_description(user_id, active, flags) + " Затем вернись к заказчику."
        if choice == "decline":
            position_prefix = "endless_escort_position:{}:{}:".format(npc_id, active["serial"])
            flags = [flag for flag in flags if flag != active_flag and not flag.startswith(position_prefix)]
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
    level = int(dict(get_player(user_id) or {}).get("level", 1))
    job = _make_job(user_id, npc_id, serial, flags, level)
    if job is None:
        return {"ok": False, "error": "no_unsearched_world_tiles"}
    job["xp"], job["credits"] = 25 + job["tier"] * 8, 15 + job["tier"] * 7
    description = _job_description(user_id, job, flags)
    message = (f"{NPC_JOBS[npc_id]['name'].capitalize()} предлагает поручение «{JOB_LABELS[job['kind']]}». "
               f"{description} Награда: {job['xp']} XP и {job['credits']} кредитов. "
               "Сложность растёт вместе с уровнем.")
    if choice == "decline":
        return {"ok": True, "status": "quest_declined",
                "message": "Ты отказался от поручения. Предложение останется доступно."}
    if choice == "offer":
        return {"ok": True, "status": "quest_offer", "message": message,
                "choices": [{"id": "accept", "label": "ПРИНЯТЬ ПОРУЧЕНИЕ"},
                            {"id": "decline", "label": "ПОЗЖЕ"}]}
    job["active_flag"] = _active_marker(job)
    flags.append(job["active_flag"])
    if job["kind"] == "escort":
        origin_x, origin_y = NPC_JOBS[npc_id]["position"]
        flags.append("endless_escort_position:{}:{}:{}:{}".format(
            npc_id, job["serial"], origin_x, origin_y
        ))
    set_story_progress(user_id, progress["scene"], flags, progress["completed"])
    return {"ok": True, "status": "quest_started", "message": message + " Поручение принято."}


def record_endless_hunt_progress(user_id, battle_reward_flag):
    """Record one distinct world-battle victory for an active hunting contract."""
    progress = get_story_progress(user_id)
    flags = [value for value in progress.get("flags", []) if isinstance(value, str)]
    job = active_endless_job(flags)
    if not job or job["kind"] != "hunt":
        return []
    marker = f"endless_hunt_progress:{job['npc_id']}:{job['serial']}:{battle_reward_flag}"
    return [marker]


def endless_job_progress(user_id, job, flags):
    """Public journal projection for an active repeatable contract."""
    return _job_progress(user_id, job, flags)
