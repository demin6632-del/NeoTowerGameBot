"""UTC-rotating exploration contracts with idempotent progress markers."""
import hashlib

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


def daily_contract_for_action(user_id, day_key, action_kind, action_id):
    """Describe progress to be applied atomically with the action's normal reward."""
    kind = daily_kind(user_id, day_key)
    if kind != action_kind:
        return None
    xp, credits = DAILY_REWARDS[kind]
    return {"day_key": day_key, "kind": kind, "action_id": str(action_id),
            "goal": DAILY_GOALS[kind], "xp": xp, "credits": credits}
