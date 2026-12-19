"""Shared story progression service for Telegram callbacks and the Mini App."""
import asyncio

from database import get_player, get_story_progress, grant_reward_once, set_story_progress

story_locks = {}


def _restart_flags(flags):
    # Preserve reward and persistent world/quest markers so replay cannot farm rewards.
    return [
        flag for flag in flags
        if flag.endswith("_rewarded")
        or flag.startswith(("world_", "quest_", "npc_relation:", "npc_memory:", "dialogue:"))
    ]


async def choose_story(user_id, choice):
    """Validate and persist one existing chapter choice for an existing player."""
    if choice not in {"forest", "road", "help", "leave", "rune", "bypass", "battle", "restart", "aftermath", "archive", "tracks"}:
        return {"ok": False, "error": "invalid_choice"}

    lock = story_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        player = await asyncio.to_thread(get_player, user_id)
        if not player:
            return {"ok": False, "error": "player_not_found"}

        state = await asyncio.to_thread(get_story_progress, user_id)
        scene = state["scene"]
        flags = list(state["flags"])

        if choice == "restart":
            flags = _restart_flags(flags)
            await asyncio.to_thread(set_story_progress, user_id, 0, flags, False)
            return {"ok": True, "scene": 0, "flags": flags, "completed": False, "battle": False}

        if choice == "battle":
            if scene != 3:
                return {"ok": False, "error": "choice_unavailable"}
            await asyncio.to_thread(set_story_progress, user_id, 3, flags, True)
            return {"ok": True, "scene": 3, "flags": flags, "completed": True, "battle": True}

        if choice == "aftermath":
            if scene != 4 or "story_battle_won" not in flags:
                return {"ok": False, "error": "choice_unavailable"}
            scene = 5
        elif choice in {"archive", "tracks"}:
            if scene != 5:
                return {"ok": False, "error": "choice_unavailable"}
            flags = [flag for flag in flags if flag not in {"archive", "tracks"}]
            flags.append(choice)
            scene = 6

        valid_choices = {
            0: {"forest", "road"},
            1: {"help", "leave"},
            2: {"rune", "bypass"},
        }
        if choice in {"aftermath", "archive", "tracks"}:
            await asyncio.to_thread(set_story_progress, user_id, scene, flags, True)
            return {"ok": True, "scene": scene, "flags": flags, "completed": True, "battle": False}

        if choice not in valid_choices.get(scene, set()):
            return {"ok": False, "error": "choice_unavailable"}

        if choice in {"forest", "road"}:
            flags = [flag for flag in flags if flag not in {"forest", "road"}]
            flags.append(choice)
            scene = 1
        elif choice in {"help", "leave"}:
            flags = [flag for flag in flags if flag not in {"help", "leave"}]
            flags.append(choice)
            if choice == "help" and "help_rewarded" not in flags:
                await asyncio.to_thread(grant_reward_once, user_id, "help_rewarded", item="health_potion")
                latest = await asyncio.to_thread(get_story_progress, user_id)
                if "help_rewarded" in latest["flags"]:
                    flags.append("help_rewarded")
            scene = 2
        elif choice in {"rune", "bypass"}:
            flags = [flag for flag in flags if flag not in {"rune", "bypass"}]
            flags.append(choice)
            if "chapter_rewarded" not in flags:
                reward_xp, reward_credits = (50, 0) if choice == "rune" else (0, 25)
                await asyncio.to_thread(
                    grant_reward_once, user_id, "chapter_rewarded", reward_xp, reward_credits
                )
                latest = await asyncio.to_thread(get_story_progress, user_id)
                if "chapter_rewarded" in latest["flags"]:
                    flags.append("chapter_rewarded")
            scene = 3

        completed = scene == 3
        await asyncio.to_thread(set_story_progress, user_id, scene, flags, completed)
        return {
            "ok": True,
            "scene": scene,
            "flags": flags,
            "completed": completed,
            "battle": False,
        }
