"""UTC-rotating exploration contracts with idempotent progress markers."""
import hashlib

from database import get_story_progress

DAILY_TYPES = ("survey", "gather", "hunt")
DAILY_LABELS = {"survey": "Разведка дня", "gather": "Сбор припасов", "hunt": "Охота дня"}
DAILY_GOALS = {"survey": 1, "gather": 2, "hunt": 2}
DAILY_REWARDS = {"survey": (20, 35), "gather": (30, 45), "hunt": (35, 50)}


def daily_kind(user_id, day_key):
    digest = hashlib.sha256("nexus-daily:{}:{}".format(int(user_id or 0), day_key).encode()).digest()
    return DAILY_TYPES[digest[0] % len(DAILY_TYPES)]


def daily_progress(user_id, day_key, flags):
    kind = daily_kind(user_id, day_key)
    prefix = "daily_world_progress:{}:{}:".format(day_key, kind)
    current = sum(flag.startswith(prefix) for flag in flags if isinstance(flag, str))
    return {"kind": kind, "title": DAILY_LABELS[kind], "current": min(current, DAILY_GOALS[kind]),
            "total": DAILY_GOALS[kind], "reward": DAILY_REWARDS[kind],
            "completed": "daily_world_done:{}".format(day_key) in flags}


def record_daily_world_progress(user_id, day_key, action_kind, action_id, flags=None):
    """Return markers/reward to add to the same atomic reward transaction."""
    if flags is None:
        progress = get_story_progress(user_id)
        flags = progress.get("flags", [])
    flags = [value for value in flags if isinstance(value, str)]
    state = daily_progress(user_id, day_key, flags)
    if state["completed"] or state["kind"] != action_kind:
        return [], 0, 0
    marker = "daily_world_progress:{}:{}:{}".format(day_key, action_kind, action_id)
    if marker in flags:
        return [], 0, 0
    markers = [marker]
    if state["current"] + 1 >= state["total"]:
        markers.append("daily_world_done:{}".format(day_key))
        xp, credits = state["reward"]
        return markers, xp, credits
    return markers, 0, 0
