import os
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

    async def test_exploration_wound_reduces_only_next_battle_hp_and_is_consumed(self):
        database.set_story_progress(87654, 0, ["world_wound_pending"], False)
        result = await execute_battle_action(87654, "start")
        self.assertTrue(result["ok"])
        self.assertEqual(result["state"]["player_hp"], HEROES["cyborg"]["hp"] - 15)
        self.assertTrue(any("ранение" in line for line in result["state"]["log"]))
        self.assertNotIn("world_wound_pending", database.get_story_progress(87654)["flags"])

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

    async def test_skill_cooldown_rejects_action_without_advancing_battle(self):
        await execute_battle_action(87654, "start")
        state = database.get_battle_session(87654)
        state["skill_cooldown"] = 2
        database.save_battle_session(87654, state)

        result = await execute_battle_action(87654, "skill")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "skill_on_cooldown")
        self.assertEqual(database.get_battle_session(87654), state)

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


if __name__ == "__main__":
    unittest.main()
