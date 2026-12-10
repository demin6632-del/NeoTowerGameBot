"""Shared, idempotent actions for the coordinate world in the Mini App."""
import asyncio

from database import get_story_progress, grant_reward_once, set_story_progress
from world import (
    COORDINATE_EVENTS,
    coordinate_event,
    coordinate_event_seen_flag,
    coordinate_event_was_seen,
    coordinate_key,
    coordinate_search_reward,
    position_from_flags,
)

world_action_locks = {}


async def perform_world_action(user_id, action):
    """Perform one server-validated action at the player's persisted coordinates."""
    if action not in {"search", "event", "resolve_event", "marta"}:
        return {"ok": False, "error": "invalid_world_action"}

    lock = world_action_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        progress = await asyncio.to_thread(get_story_progress, user_id)
        flags = [flag for flag in progress["flags"] if isinstance(flag, str)]
        x, y = position_from_flags(flags)
        key = coordinate_key(x, y)

        if action == "search":
            reward_flag = f"world_found_{key}"
            if reward_flag in flags:
                return {"ok": True, "status": "already_searched",
                        "message": "Ты уже исследовал эту местность. Новых припасов не осталось."}
            reward = coordinate_search_reward(x, y)
            extra_flags = ["world_looted_sunken_archive"] if (x, y) == (0, 1) else []
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, reward_flag, reward["xp"],
                reward["credits"], extra_flags=extra_flags
            )
            if not granted:
                return {"ok": True, "status": "already_searched",
                        "message": "Эта находка уже была получена."}
            return {"ok": True, "status": "searched", "message": "Ты обнаружил тайник.",
                    "xp": reward["xp"], "credits": reward["credits"]}

        if action in {"event", "resolve_event"}:
            event = coordinate_event(x, y)
            event_index = COORDINATE_EVENTS.index(event)
            pending_flag = f"world_pending_{key}_{event_index}"
            reward_flag = coordinate_event_seen_flag(x, y, event_index)
            if action == "event":
                if coordinate_event_was_seen(flags, x, y, event_index):
                    return {"ok": True, "status": "already_seen",
                            "message": "Событие в этой местности уже завершено."}
                if pending_flag not in flags:
                    flags = [flag for flag in flags if not flag.startswith(f"world_pending_{key}_")]
                    flags.append(pending_flag)
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                return {"ok": True, "status": "event",
                        "message": event[0], "choice_label": event[1]}
            if coordinate_event_was_seen(flags, x, y, event_index) or pending_flag not in flags:
                return {"ok": False, "error": "event_unavailable"}
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, reward_flag, event[2], event[3],
                remove_flags=[pending_flag]
            )
            if not granted:
                return {"ok": False, "error": "event_already_rewarded"}
            return {"ok": True, "status": "event_resolved",
                    "message": f"Событие завершено: {event[1]}.",
                    "xp": event[2], "credits": event[3]}

        if (x, y) != (0, 0):
            return {"ok": False, "error": "marta_not_here"}
        if "quest_archive_done" in flags:
            return {"ok": True, "status": "quest_done",
                    "message": "Марта благодарно кивает. «Некоторые страницы лучше не читать вслух. Но теперь я знаю, что память ещё жива»."}
        if "quest_archive_started" not in flags:
            flags.append("quest_archive_started")
            await asyncio.to_thread(
                set_story_progress, user_id, progress["scene"], flags,
                progress["completed"]
            )
            return {"ok": True, "status": "quest_started",
                    "message": "Марта просит найти страницу с печатью Эйдраса в Затонувшем архиве. Задание принято: «Страница, пережившая пепел»."}
        if "world_looted_sunken_archive" not in flags:
            return {"ok": True, "status": "quest_waiting",
                    "message": "Марта ждёт страницу. Ищи зал под старой библиотекой, где вода хранит то, что огонь не уничтожил."}
        granted = await asyncio.to_thread(
            grant_reward_once, user_id, "quest_archive_done", 70, 60
        )
        if not granted:
            return {"ok": True, "status": "quest_done",
                    "message": "Награда за поручение уже получена."}
        return {"ok": True, "status": "quest_completed",
                "message": "Марта узнаёт печать на странице. «Значит, Эйдрас ещё не исчез окончательно». Поручение выполнено.",
                "xp": 70, "credits": 60}
