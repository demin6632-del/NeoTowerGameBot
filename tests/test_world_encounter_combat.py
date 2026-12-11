import os
import tempfile
import unittest
from unittest.mock import patch

import database
from combat_service import execute_battle_action, start_world_encounter
from heroes import HEROES


class WorldEncounterCombatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "world-combat.db")
        database.init_db()
        hero = HEROES["cyborg"]
        database.create_player(987654, "WorldCombatTester", "cyborg", hero["hp"], hero["damage"], hero["armor"])
        database.set_story_progress(987654, 0, ["world_pending_2_3_7_0"])

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    async def asyncTearDown(self):
        from combat_service import battle_locks
        battle_locks.pop(987654, None)

    async def test_start_creates_separate_world_battle(self):
        result = await start_world_encounter(
            987654, "world_pending_2_3_7_0", "world_event_seen_2_3_0"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["state"]["mode"], "world")
        self.assertEqual(database.get_player(987654)["floor"], 1)
        self.assertEqual(database.get_battle_session(987654)["enemy"]["name"], "Командир теневой засады")

    async def test_regional_enemy_uses_its_own_archetype_and_tier(self):
        enemy = {
            "name": "Рыцарь инея", "hp_multiplier": 1.42,
            "damage_multiplier": 0.82, "armor": 6, "loot_tier": "rare",
        }
        result = await start_world_encounter(
            987654, "world_pending_2_3_7_0", "world_event_seen_2_3_1",
            70, 55, enemy_config=enemy,
        )
        self.assertTrue(result["ok"])
        state = result["state"]
        self.assertEqual(state["enemy"]["name"], "Рыцарь инея")
        self.assertEqual(state["enemy"]["enemy_armor"], 6)
        self.assertEqual(state["world_encounter"]["loot_tier"], "rare")
        self.assertGreaterEqual(state["enemy"]["hp"], 1)
        self.assertEqual(database.get_player(987654)["floor"], 1)

    async def test_roaming_regional_enemy_uses_its_own_archetype_and_reward(self):
        from world import REGIONAL_ROAMING_ENCOUNTERS
        enemy = REGIONAL_ROAMING_ENCOUNTERS[15]
        result = await start_world_encounter(
            987654, "world_pending_2_3_7_0", "world_event_seen_2_3_2",
            enemy["xp"], enemy["credits"], enemy_config=enemy,
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["state"]["enemy"]["name"], "Инеевый волк")
        self.assertEqual(result["state"]["enemy"]["enemy_armor"], 2)
        self.assertEqual(result["state"]["world_encounter"]["loot_tier"], "rare")
        self.assertEqual(database.get_player(987654)["floor"], 1)

    async def test_regional_boss_metadata_is_persisted_for_battle_phases(self):
        from world import REGIONAL_BOSS_ENCOUNTERS
        boss = REGIONAL_BOSS_ENCOUNTERS[11]
        result = await start_world_encounter(
            987654, "world_pending_2_3_11_0", "world_event_seen_2_3_11",
            boss["xp"], boss["credits"], enemy_config=boss,
        )
        self.assertTrue(result["ok"])
        enemy = result["state"]["enemy"]
        self.assertTrue(enemy["boss"])
        self.assertEqual(enemy["special"], "Казнь ледяного ордена")
        self.assertEqual(enemy["phase_effect"], "frenzy")
        self.assertEqual(enemy["phase_label"], "Ледяное безумие")

    async def test_victory_rewards_once_and_does_not_advance_tower(self):
        await start_world_encounter(987654, "world_pending_2_3_7_0", "world_event_seen_2_3_0")
        def lethal_turn(player, state, action):
            state["enemy_hp"] = 0
            state["player_hp"] -= 9
            return state
        with patch("combat_service.battle_turn", side_effect=lethal_turn):
            result = await execute_battle_action(987654, "attack")
        self.assertEqual(result["outcome"], "victory")
        self.assertTrue(result["awarded"])
        player = database.get_player(987654)
        self.assertEqual(player["floor"], 1)
        self.assertEqual(player["xp"], 26)
        self.assertEqual(player["credits"], 18)
        self.assertEqual(player["current_hp"], player["hp"] - 9)
        flags = database.get_story_progress(987654)["flags"]
        self.assertIn("world_event_seen_2_3_0", flags)
        self.assertNotIn("world_pending_2_3_7_0", flags)
        self.assertIsNone(database.get_battle_session(987654))

    async def test_defeat_consumes_event_and_respawns_at_quarter_health(self):
        await start_world_encounter(987654, "world_pending_2_3_7_0", "world_event_seen_2_3_0")
        def lethal_enemy_turn(player, state, action):
            state["player_hp"] = 0
            state["enemy_hp"] = 10
            return state
        with patch("combat_service.battle_turn", side_effect=lethal_enemy_turn):
            result = await execute_battle_action(987654, "attack")
        self.assertEqual(result["outcome"], "defeat")
        self.assertEqual(database.get_player(987654)["current_hp"], max(1, int(database.get_player(987654)["hp"] * 0.25)))
        flags = database.get_story_progress(987654)["flags"]
        self.assertIn("world_event_seen_2_3_0", flags)
        self.assertNotIn("world_pending_2_3_7_0", flags)

    async def test_escape_consumes_event_without_reward(self):
        await start_world_encounter(987654, "world_pending_2_3_7_0", "world_event_seen_2_3_0")
        result = await execute_battle_action(987654, "escape")
        self.assertEqual(result["outcome"], "escaped")
        player = database.get_player(987654)
        self.assertEqual(player["xp"], 0)
        self.assertEqual(player["credits"], 0)
        flags = database.get_story_progress(987654)["flags"]
        self.assertIn("world_event_seen_2_3_0", flags)
        self.assertNotIn("world_pending_2_3_7_0", flags)


if __name__ == "__main__":
    unittest.main()
