import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import database
from combat_service import execute_battle_action
from heroes import HEROES


class CombatServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "combat.db")
        database.init_db()
        hero = HEROES["cyborg"]
        database.create_player(87654, "CombatTester", "cyborg", hero["hp"], hero["damage"], hero["armor"])

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    async def asyncTearDown(self):
        from combat_service import battle_locks
        battle_locks.pop(87654, None)

    async def test_manual_and_auto_battles_use_same_floor_material_drop(self):
        from combat_service import battle_material_drop
        self.assertEqual(battle_material_drop(1), "scrap_metal")
        self.assertEqual(battle_material_drop(3), "scrap_metal")
        self.assertEqual(battle_material_drop(4), "beast_hide")
        self.assertEqual(battle_material_drop(6), "beast_hide")
        self.assertEqual(battle_material_drop(7), "abyss_crystal")
        self.assertEqual(battle_material_drop(10), "abyss_crystal")

    async def test_start_creates_shared_persisted_battle(self):
        result = await execute_battle_action(87654, "start")
        self.assertTrue(result["ok"])
        self.assertEqual(result["outcome"], "active")
        self.assertTrue(result["state"]["battle_id"])
        self.assertEqual(database.get_battle_session(87654), result["state"])

    async def test_attack_updates_the_same_saved_battle(self):
        await execute_battle_action(87654, "start")
        before = database.get_battle_session(87654)
        result = await execute_battle_action(87654, "attack")
        self.assertTrue(result["ok"])
        self.assertIn(result["outcome"], {"active", "victory", "defeat"})
        if result["outcome"] == "active":
            after = database.get_battle_session(87654)
            self.assertEqual(after["battle_id"], before["battle_id"])
            self.assertLess(after["enemy_hp"], before["enemy_hp"])
            self.assertGreater(after["enemy_turns"], before["enemy_turns"])

    async def test_potion_consumes_one_owned_potion_and_persists_turn(self):
        database.add_item(87654, "health_potion")
        await execute_battle_action(87654, "start")
        state = database.get_battle_session(87654)
        state["player_hp"] -= 50
        database.save_battle_session(87654, state)

        result = await execute_battle_action(87654, "potion")
        self.assertTrue(result["ok"])
        self.assertNotIn("health_potion", database.get_inventory(87654))
        if result["outcome"] == "active":
            self.assertEqual(database.get_battle_session(87654), result["state"])

    async def test_battle_progress_save_is_atomic_when_session_write_fails(self):
        await execute_battle_action(87654, "start")
        original_state = database.get_battle_session(87654)
        original_player = database.get_player(87654)
        changed_state = dict(original_state)
        changed_state["player_hp"] = max(1, original_state["player_hp"] - 7)
        changed_state["enemy_hp"] = max(1, original_state["enemy_hp"] - 9)

        db = database.connect()
        try:
            db.execute("""
                CREATE TRIGGER fail_battle_session_update
                BEFORE UPDATE ON battle_sessions
                BEGIN
                    SELECT RAISE(ABORT, 'simulated crash during battle save');
                END
            """)
            db.commit()
        finally:
            db.close()

        with self.assertRaises(Exception):
            database.save_battle_progress(87654, changed_state)

        self.assertEqual(database.get_battle_session(87654), original_state)
        player_after = database.get_player(87654)
        self.assertEqual(player_after["current_hp"], original_player["current_hp"])

    async def test_battle_progress_save_commits_hp_and_session_together(self):
        await execute_battle_action(87654, "start")
        state = database.get_battle_session(87654)
        state["player_hp"] = max(1, state["player_hp"] - 11)
        state["enemy_hp"] = max(1, state["enemy_hp"] - 13)

        self.assertTrue(database.save_battle_progress(87654, state))
        self.assertEqual(database.get_battle_session(87654), state)
        self.assertEqual(
            database.get_player(87654)["current_hp"], state["player_hp"]
        )

    async def test_skill_cooldown_rejects_action_without_advancing_battle(self):
        await execute_battle_action(87654, "start")
        state = database.get_battle_session(87654)
        state["skill_cooldown"] = 2
        database.save_battle_session(87654, state)

        result = await execute_battle_action(87654, "skill")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "skill_on_cooldown")
        self.assertEqual(database.get_battle_session(87654), state)

    async def test_duplicate_request_id_replays_result_without_advancing_battle_twice(self):
        await execute_battle_action(87654, "start")
        calls = []

        def deterministic_turn(player, state, action):
            calls.append(action)
            state["enemy_hp"] -= 1
            state["enemy_turns"] += 1
            return state

        with patch("combat_service.battle_turn", side_effect=deterministic_turn):
            first = await execute_battle_action(
                87654, "attack", request_id="retry-attack-0001"
            )
            replay = await execute_battle_action(
                87654, "attack", request_id="retry-attack-0001"
            )
            self.assertEqual(first, replay)
            self.assertEqual(len(calls), 1)

            second_turn = await execute_battle_action(
                87654, "attack", request_id="retry-attack-0002"
            )

        self.assertTrue(second_turn["ok"])
        self.assertEqual(len(calls), 2)
        saved = database.get_battle_session(87654)
        self.assertEqual(saved["enemy_turns"], first["state"]["enemy_turns"] + 1)
        self.assertEqual(saved["enemy_hp"], first["state"]["enemy_hp"] - 1)

    async def test_battle_and_request_receipt_survive_a_new_python_process(self):
        await execute_battle_action(87654, "start")

        def deterministic_turn(player, state, action):
            state["enemy_hp"] -= 1
            state["enemy_turns"] += 1
            return state

        with patch("combat_service.battle_turn", side_effect=deterministic_turn):
            original = await execute_battle_action(
                87654, "attack", request_id="restart-replay-0001"
            )

        saved_before_restart = database.get_battle_session(87654)
        self.assertEqual(saved_before_restart, original["state"])

        child_code = """
import asyncio
import json
import combat_service
from database import get_battle_session
from unittest.mock import patch

def deterministic_turn(player, state, action):
    state["enemy_hp"] -= 1
    state["enemy_turns"] += 1
    return state

async def run():
    with patch("combat_service.battle_turn", side_effect=deterministic_turn):
        replay = await combat_service.execute_battle_action(
            87654, "attack", request_id="restart-replay-0001"
        )
        next_action = await combat_service.execute_battle_action(
            87654, "attack", request_id="after-restart-attack-0002"
        )
    print(json.dumps({
        "replay": replay,
        "next_action": next_action,
        "saved": get_battle_session(87654),
    }, ensure_ascii=False))

asyncio.run(run())
"""
        env = os.environ.copy()
        env.pop("DATABASE_URL", None)
        env["DATABASE_PATH"] = database.DATABASE
        completed = subprocess.run(
            [sys.executable, "-c", child_code],
            check=True,
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        recovered = json.loads(completed.stdout)

        self.assertEqual(recovered["replay"], original)
        self.assertTrue(recovered["next_action"]["ok"])
        self.assertEqual(recovered["next_action"]["outcome"], "active")
        self.assertEqual(
            recovered["saved"]["battle_id"], saved_before_restart["battle_id"]
        )
        self.assertEqual(
            recovered["saved"]["enemy_turns"], saved_before_restart["enemy_turns"] + 1
        )
        self.assertEqual(
            recovered["saved"]["enemy_hp"], saved_before_restart["enemy_hp"] - 1
        )

    async def test_duplicate_request_claim_is_atomic_under_parallel_calls(self):
        from concurrent.futures import ThreadPoolExecutor

        def claim(_):
            return database.claim_battle_action_request(
                87654, "parallel-attack-0001", now=1_800_000_000
            )["status"]

        with ThreadPoolExecutor(max_workers=12) as pool:
            statuses = list(pool.map(claim, range(24)))

        self.assertEqual(statuses.count("claimed"), 1)
        self.assertEqual(statuses.count("processing"), 23)

    async def test_victory_reward_is_granted_once_and_battle_is_removed(self):
        await execute_battle_action(87654, "start")

        def lethal_turn(player, state, action):
            state["enemy_hp"] = 0
            return state

        with patch("combat_service.battle_turn", side_effect=lethal_turn):
            result = await execute_battle_action(87654, "attack")

        self.assertTrue(result["ok"])
        self.assertEqual(result["outcome"], "victory")
        self.assertTrue(result["awarded"])
        self.assertIsNone(database.get_battle_session(87654))
        player = database.get_player(87654)
        self.assertEqual(player["credits"], result["reward"])
        self.assertEqual(player["xp"], result["xp_reward"])


    async def test_hunted_guardian_victory_unlocks_story_clue_and_consumes_pending_flag(self):
        from combat_service import start_world_encounter
        pending = "story_route_depth_pending:hunted"
        database.set_story_progress(87654, 0, [pending], False)
        started = await start_world_encounter(
            87654, pending, "story_route_guardian_done:hunted", 130, 100,
            enemy_config={
                "name": "Охотник-отражение", "hp_multiplier": 0.9,
                "damage_multiplier": 0.35, "armor": 3, "boss": True,
                "loot_tier": "rare",
            },
        )
        self.assertTrue(started["ok"])

        def lethal_turn(player, state, action):
            state["enemy_hp"] = 0
            return state

        with patch("combat_service.battle_turn", side_effect=lethal_turn):
            result = await execute_battle_action(87654, "attack")

        self.assertEqual(result["outcome"], "victory")
        progress = database.get_story_progress(87654)
        self.assertIn("story_route_depth_done:hunted", progress["flags"])
        self.assertIn("story_route_guardian_done:hunted", progress["flags"])
        self.assertIn("story_route_depth_clue:hunted:guardian", progress["flags"])
        self.assertNotIn(pending, progress["flags"])


if __name__ == "__main__":
    unittest.main()


    async def test_winter_boss_victory_grants_campaign_shards_and_completion_flag(self):
        from combat_service import start_world_encounter
        pending = "winter_daily_pending_14"
        database.set_story_progress(87654, 0, [pending], False)
        started = await start_world_encounter(
            87654, pending, "winter_daily_battle_victory_14", 150, 120,
            enemy_config={
                "name": "Ледяной узурпатор", "hp_multiplier": 1.0,
                "damage_multiplier": 0.3, "armor": 2, "boss": True,
                "loot_tier": "rare",
                "extra_items": {"snowflake_shard": 5},
                "extra_flags": ["winter_daily_done_14", "winter_daily_choice_14:guard"],
            },
        )
        self.assertTrue(started["ok"])

        def lethal_turn(player, state, action):
            state["enemy_hp"] = 0
            return state

        with patch("combat_service.battle_turn", side_effect=lethal_turn):
            result = await execute_battle_action(87654, "attack")

        self.assertEqual(result["outcome"], "victory")
        progress = database.get_story_progress(87654)
        self.assertIn("winter_daily_done_14", progress["flags"])
        self.assertNotIn(pending, progress["flags"])
        self.assertEqual(database.get_inventory(87654).count("snowflake_shard"), 5)
