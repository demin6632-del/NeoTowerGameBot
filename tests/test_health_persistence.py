import os
import tempfile
import unittest
from unittest.mock import patch

import database
from combat_service import execute_battle_action
from heroes import HEROES


class PersistentHealthTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "health.db")
        database.init_db()
        hero = HEROES["cyborg"]
        database.create_player(7654321, "HealthTester", "cyborg", hero["hp"], hero["damage"], hero["armor"])

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    async def asyncTearDown(self):
        from combat_service import battle_locks
        battle_locks.pop(7654321, None)

    async def test_new_player_starts_at_maximum_current_health(self):
        player = database.get_player(7654321)
        self.assertEqual(player["current_hp"], player["hp"])

    async def test_restart_migration_does_not_restore_a_legitimate_zero_hp_value(self):
        database.update_current_hp(7654321, 0)
        database.init_db()
        self.assertEqual(database.get_player(7654321)["current_hp"], 0)

    async def test_world_wound_cannot_reduce_health_below_one(self):
        database.update_current_hp(7654321, 5)
        database.set_story_progress(7654321, 0, ["pending"])
        database.resolve_world_event_once(
            7654321, "hazard_once", 0, remove_flags=["pending"], hp_damage=18
        )
        self.assertEqual(database.get_player(7654321)["current_hp"], 1)

    async def test_treatment_restores_health_and_charges_once_per_action(self):
        database.update_current_hp(7654321, 50)
        database.add_reward(7654321, 0, 50)
        result = database.rest_player(7654321, cost=20, healing=40)
        player = database.get_player(7654321)
        self.assertTrue(result["ok"])
        self.assertEqual(result["healed"], 40)
        self.assertEqual(player["current_hp"], 90)
        self.assertEqual(player["credits"], 30)

    async def test_world_hazard_damage_is_atomic_and_consumes_pending_event(self):
        database.set_story_progress(7654321, 0, ["world_pending_0_0_7_0"])
        before = database.get_player(7654321)
        loss = database.resolve_world_event_once(
            7654321, "world_event_seen_0_0_0", 0,
            remove_flags=["world_pending_0_0_7_0"], hp_damage=18
        )
        after = database.get_player(7654321)
        self.assertEqual(loss, 0)
        self.assertEqual(after["current_hp"], before["current_hp"] - 18)
        self.assertIn("world_event_seen_0_0_0", database.get_story_progress(7654321)["flags"])

    async def test_active_combat_persists_remaining_health(self):
        await execute_battle_action(7654321, "start")

        def damaged_turn(player, state, action):
            state["player_hp"] -= 7
            state["enemy_hp"] -= 1
            return state

        with patch("combat_service.battle_turn", side_effect=damaged_turn):
            result = await execute_battle_action(7654321, "attack")
        self.assertEqual(result["outcome"], "active")
        self.assertEqual(database.get_player(7654321)["current_hp"], result["state"]["player_hp"])

    async def test_victory_keeps_remaining_health_after_rewards(self):
        await execute_battle_action(7654321, "start")

        def lethal_turn(player, state, action):
            state["player_hp"] -= 11
            state["enemy_hp"] = 0
            return state

        with patch("combat_service.battle_turn", side_effect=lethal_turn):
            result = await execute_battle_action(7654321, "attack")
        player = database.get_player(7654321)
        self.assertEqual(result["outcome"], "victory")
        self.assertEqual(player["current_hp"], result["state"]["player_hp"])


if __name__ == "__main__":
    unittest.main()
