"""Shared battle action service used by Telegram and the Mini App."""
import asyncio
import uuid

from battle import battle_turn, start_battle
from database import (
    complete_battle_victory,
    delete_battle_session,
    get_battle_session,
    get_inventory,
    get_player,
    remove_item,
    save_battle_session,
    save_battle_progress,
    update_current_hp,
    grant_reward_once,
    resolve_world_event_once,
    record_alpha_test_activity,
    claim_battle_action_request,
    complete_battle_action_request,
    apply_equipment_wear,
)
from tower import MAX_FLOOR
from world import material_for_loot_tier
from tower_run_service import start_tower_room_battle, complete_tower_combat_room, get_tower_run, current_tower_room
from boss_system import boss_loot_for_floor, boss_recipe_unlocks_for_floor

battle_locks = {}


def battle_material_drop(floor):
    """Keep material rewards identical for manual and automatic combat."""
    floor = int(floor)
    return "scrap_metal" if floor <= 3 else "beast_hide" if floor <= 6 else "abyss_crystal"


def _battle_id(state):
    if not state.get("battle_id"):
        state["battle_id"] = uuid.uuid4().hex
    return state


async def start_world_encounter(user_id, pending_flag, reward_flag, xp_reward=26, credit_reward=18,
                               enemy_config=None):
    """Start a persistent open-world encounter without touching tower progression."""
    enemy_config = dict(enemy_config or {})
    lock = battle_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        player = await asyncio.to_thread(get_player, user_id)
        if not player:
            return {"ok": False, "error": "player_not_found"}
        existing = await asyncio.to_thread(get_battle_session, user_id)
        if existing:
            return {"ok": False, "error": "battle_already_active"}
        maximum_hp = max(1, int(player["hp"]))
        current_hp = max(1, min(int(player["current_hp"] if "current_hp" in player.keys() else maximum_hp), maximum_hp))
        enemy_hp = max(90, int(maximum_hp * float(enemy_config.get("hp_multiplier", 1.15))))
        enemy_damage = max(8, int(player["damage"] * float(enemy_config.get("damage_multiplier", 0.55))))
        enemy_name = enemy_config.get("name", "Командир теневой засады")
        state = {
            "battle_id": uuid.uuid4().hex, "mode": "world",
            "world_encounter": {"pending_flag": pending_flag, "reward_flag": reward_flag,
                "xp_reward": int(xp_reward), "credit_reward": int(credit_reward),
                "loot_tier": enemy_config.get("loot_tier", "common")},
            "enemy": {
                "name": enemy_name, "hp": enemy_hp, "damage": enemy_damage,
                "enemy_armor": int(enemy_config.get("armor", 2)), "reward": 0,
                **{key: enemy_config[key] for key in (
                    "boss", "special", "special_multiplier", "trait", "phase_threshold",
                    "phase_damage_bonus", "phase_armor_bonus", "phase_label", "phase_effect",
                    "phase_drain_ratio", "phase_burn_damage", "phase_frenzy_every",
                    "phase_frenzy_bonus", "phase_armor_pierce"
                ) if key in enemy_config},
            },
            "player_hp": current_hp, "enemy_hp": enemy_hp,
            "log": [f"⚔️ {enemy_name} преграждает путь. Начинается региональное сражение."],
            "skill_cooldown": 0, "enemy_turns": 0, "enemy_phase_two": False,
        }
        await asyncio.to_thread(save_battle_session, user_id, state)
        return {"ok": True, "state": state}


async def _execute_battle_action_once(user_id, action):
    """Apply one validated action to the same persisted battle used by Telegram."""
    if action not in {"start", "attack", "skill", "defend", "potion", "escape"}:
        return {"ok": False, "error": "invalid_action"}

    lock = battle_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        player = await asyncio.to_thread(get_player, user_id)
        if not player:
            return {"ok": False, "error": "player_not_found"}

        state = await asyncio.to_thread(get_battle_session, user_id)
        if action == "start":
            if state is None:
                tower_run = await asyncio.to_thread(get_tower_run, user_id)
                tower_room = current_tower_room(tower_run)
                if tower_run and tower_run.get("status") == "active":
                    if not tower_room or tower_room.get("type") not in {"battle", "elite", "boss"}:
                        return {"ok": False, "error": "tower_room_not_combat"}
                    started = await asyncio.to_thread(start_tower_room_battle, user_id)
                    if not started.get("ok"):
                        return started
                    state = started["state"]
                else:
                    if player["tower_cleared"]:
                        return {"ok": False, "error": "tower_completed"}
                    state = start_battle(player, player["floor"])
            state = _battle_id(state)
            await asyncio.to_thread(save_battle_session, user_id, state)
            return {"ok": True, "outcome": "active", "state": state}

        if state is None:
            tower_run = await asyncio.to_thread(get_tower_run, user_id)
            tower_room = current_tower_room(tower_run)
            if tower_run and tower_run.get("status") == "active":
                if not tower_room or tower_room.get("type") not in {"battle", "elite", "boss"}:
                    return {"ok": False, "error": "tower_room_not_combat"}
                started = await asyncio.to_thread(start_tower_room_battle, user_id)
                if not started.get("ok"):
                    return started
                state = started["state"]
            else:
                if player["tower_cleared"]:
                    return {"ok": False, "error": "tower_completed"}
                state = start_battle(player, player["floor"])

        state = _battle_id(state)
        if action == "skill" and int(state.get("skill_cooldown", 0)) > 0:
            return {"ok": False, "error": "skill_on_cooldown"}

        if action == "potion":
            inventory = await asyncio.to_thread(get_inventory, user_id)
            if "health_potion" not in inventory:
                return {"ok": False, "error": "no_potions"}
            if state["player_hp"] >= player["hp"]:
                return {"ok": False, "error": "hp_full"}
            removed = await asyncio.to_thread(remove_item, user_id, "health_potion")
            if not removed:
                return {"ok": False, "error": "no_potions"}

        if action == "escape":
            await asyncio.to_thread(update_current_hp, user_id, state["player_hp"])
            if state.get("mode") == "world":
                encounter = state.get("world_encounter", {})
                await asyncio.to_thread(resolve_world_event_once, user_id,
                    encounter.get("reward_flag", ""), 0,
                    remove_flags=[encounter.get("pending_flag", "")])
            await asyncio.to_thread(delete_battle_session, user_id)
            return {"ok": True, "outcome": "escaped", "state": None, "current_hp": state["player_hp"], "world_encounter": state.get("mode") == "world"}

        state = battle_turn(player, state, action)
        if state["enemy_hp"] <= 0:
            if state.get("mode") == "tower_room":
                run_id = state.get("tower_run_id", "")
                room_id = state.get("tower_room_id", "")
                floor = int(state.get("floor", player["floor"]))
                reward = max(1, int(state["enemy"].get("reward", 100)))
                xp_reward = 60 + floor * 20
                material = battle_material_drop(floor)
                reward_key = f"tower-room:{run_id}:{room_id}"
                run_before = await asyncio.to_thread(get_tower_run, user_id)
                room_before = current_tower_room(run_before)
                boss_victory = bool(room_before and room_before.get("type") == "boss")
                boss_unlocks = ([
                    "recipe_unlocked:guardian_armor",
                    "recipe_unlocked:guardian_shield",
                    "recipe_unlocked:titan_gauntlets",
                    *boss_recipe_unlocks_for_floor(floor),
                ] if boss_victory else [])
                awarded = await asyncio.to_thread(
                    grant_reward_once, user_id, reward_key, xp_reward, reward,
                    item=material,
                    extra_items=(["guardian_trophy", "guardian_crown", boss_loot_for_floor(floor)]
                                 if boss_victory else []),
                    extra_flags=boss_unlocks,
                )
                completed = await asyncio.to_thread(
                    complete_tower_combat_room, user_id, run_id, room_id
                )
                if not completed.get("ok"):
                    if completed.get("error") == "room_already_resolved":
                        await asyncio.to_thread(delete_battle_session, user_id)
                        return {"ok": True, "outcome": "victory", "state": state,
                                "awarded": False, "reward": 0, "xp_reward": 0,
                                "enemy_name": state["enemy"]["name"], "tower_room": True,
                                "tower_run": get_tower_run(user_id)}
                    return {"ok": False, "error": "tower_room_completion_failed"}
                await asyncio.to_thread(update_current_hp, user_id, state["player_hp"])
                await asyncio.to_thread(delete_battle_session, user_id)
                if awarded:
                    await asyncio.to_thread(apply_equipment_wear, user_id, 3)
                    await asyncio.to_thread(record_alpha_test_activity, user_id, "battle")
                return {
                    "ok": True, "outcome": "victory", "state": state,
                    "awarded": bool(awarded), "reward": reward if awarded else 0,
                    "xp_reward": xp_reward if awarded else 0,
                    "enemy_name": state["enemy"]["name"], "tower_room": True,
                    "tower_floor_completed": bool(completed.get("floor_completed")),
                    "tower_run": completed.get("run"),
                    "material": material if awarded else None,
                    "boss_trophy": bool(awarded and boss_victory),
                }
            if state.get("mode") == "world":
                encounter = state.get("world_encounter", {})
                await asyncio.to_thread(update_current_hp, user_id, state["player_hp"])
                material_drop = material_for_loot_tier(encounter.get("loot_tier", "common"))
                from endless_quest_service import record_endless_hunt_progress
                hunt_flags = await asyncio.to_thread(
                    record_endless_hunt_progress, user_id,
                    encounter.get("reward_flag", ""),
                )
                from datetime import datetime, timezone
                from daily_quest_service import daily_contract_for_action
                day_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                daily_contract = daily_contract_for_action(
                    user_id, day_key, "hunt", encounter.get("reward_flag", "")
                )
                awarded = await asyncio.to_thread(grant_reward_once, user_id,
                    encounter.get("reward_flag", ""), int(encounter.get("xp_reward", 0)),
                    int(encounter.get("credit_reward", 0)), item=material_drop,
                    extra_flags=hunt_flags,
                    remove_flags=[encounter.get("pending_flag", "")],
                    daily_contract=daily_contract)
                if awarded:
                    await asyncio.to_thread(apply_equipment_wear, user_id, 3)
                    await asyncio.to_thread(record_alpha_test_activity, user_id, "battle")
                await asyncio.to_thread(delete_battle_session, user_id)
                return {"ok": True, "outcome": "victory", "state": state,
                    "awarded": bool(awarded),
                    "reward": int(encounter.get("credit_reward", 0)) if awarded else 0,
                    "xp_reward": int(encounter.get("xp_reward", 0)) if awarded else 0,
                    "enemy_name": state["enemy"]["name"], "world_encounter": True,
                    "loot_tier": encounter.get("loot_tier", "common"),
                    "material": material_drop if awarded else None}
            defeated_floor = int(player["floor"])
            reward = int(state["enemy"].get("reward", 100))
            xp_reward = 100 + defeated_floor * 25
            awarded = await asyncio.to_thread(
                complete_battle_victory,
                user_id, state["battle_id"], defeated_floor,
                MAX_FLOOR, xp_reward, reward,
                battle_material_drop(defeated_floor),
                state["player_hp"],
            )
            if awarded:
                await asyncio.to_thread(apply_equipment_wear, user_id, 3)
                await asyncio.to_thread(record_alpha_test_activity, user_id, "battle")
            return {
                "ok": True, "outcome": "victory", "state": state,
                "awarded": bool(awarded), "reward": reward if awarded else 0,
                "xp_reward": xp_reward if awarded else 0,
                "enemy_name": state["enemy"]["name"], "floor": defeated_floor,
            }

        if state["player_hp"] <= 0:
            await asyncio.to_thread(apply_equipment_wear, user_id, 5)
            respawn_hp = max(1, int(player["hp"] * 0.25))
            if state.get("mode") == "world":
                encounter = state.get("world_encounter", {})
                await asyncio.to_thread(resolve_world_event_once, user_id,
                    encounter.get("reward_flag", ""), 0,
                    remove_flags=[encounter.get("pending_flag", "")])
            await asyncio.to_thread(update_current_hp, user_id, respawn_hp)
            await asyncio.to_thread(delete_battle_session, user_id)
            return {"ok": True, "outcome": "defeat", "state": state, "respawn_hp": respawn_hp, "world_encounter": state.get("mode") == "world"}

        await asyncio.to_thread(save_battle_progress, user_id, state)
        return {"ok": True, "outcome": "active", "state": state}



async def execute_battle_action(user_id, action, request_id=None):
    """Execute a battle command once for a stable transport request ID.

    Requests without an ID retain backward-compatible behavior. Mini App and
    Telegram entry points supply stable IDs so network/webhook retries replay
    the original result instead of consuming another turn or item.
    """
    if request_id is None:
        return await _execute_battle_action_once(user_id, action)

    if (
        not isinstance(request_id, str)
        or not 8 <= len(request_id) <= 128
        or not request_id.isascii()
        or not all(char.isalnum() or char in "-_:." for char in request_id)
    ):
        return {"ok": False, "error": "invalid_request_id"}

    claim = await asyncio.to_thread(
        claim_battle_action_request, user_id, request_id
    )
    if claim["status"] == "complete":
        return claim["response"]
    if claim["status"] == "processing":
        return {"ok": False, "error": "duplicate_in_progress"}
    if claim["status"] != "claimed":
        return {"ok": False, "error": "idempotency_unavailable"}

    try:
        result = await _execute_battle_action_once(user_id, action)
        stored = await asyncio.to_thread(
            complete_battle_action_request, user_id, request_id, result
        )
        if not stored:
            return {"ok": False, "error": "idempotency_store_failed"}
        return result
    except Exception:
        # Keep the request claimed if execution failed mid-flight: some
        # database side effects may already have committed, so releasing it
        # could let a transport retry apply the same turn twice.
        await asyncio.to_thread(
            complete_battle_action_request,
            user_id, request_id, {"ok": False, "error": "action_failed"}
        )
        raise
