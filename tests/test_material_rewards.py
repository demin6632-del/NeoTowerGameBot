import os
import tempfile
import unittest
from unittest.mock import patch

import database
from combat_service import execute_battle_action, start_world_encounter
from heroes import HEROES
from world import coordinate_key, coordinate_search_reward, material_for_loot_tier
from world_service import perform_world_action


class MaterialRewardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "materials.db")
        database.init_db()
        hero = HEROES["cyborg"]
        database.create_player(987651, "MaterialTester", "cyborg",
                               hero["hp"], hero["damage"], hero["armor"])
        database.set_story_progress(987651, 0, [])

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    async def asyncTearDown(self):
        from combat_service import battle_locks
        battle_locks.pop(987651, None)

    def test_loot_tiers_map_to_progressively_rarer_materials(self):
        self.assertEqual(material_for_loot_tier("common"), "scrap_metal")
        self.assertEqual(material_for_loot_tier("uncommon"), "beast_hide")
        self.assertEqual(material_for_loot_tier("rare"), "abyss_crystal")

    async def test_world_search_grants_stackable_material_once(self):
        reward = coordinate_search_reward(0, 0)
        self.assertEqual(reward["material"], "scrap_metal")
        result = await perform_world_action(987651, "search")
        self.assertTrue(result["ok"])
        self.assertEqual(result["material"], "scrap_metal")
        self.assertEqual(result["material_quantity"], reward["material_quantity"])
        self.assertEqual(database.get_inventory(987651).count("scrap_metal"), reward["material_quantity"])
        repeated = await perform_world_action(987651, "search")
        self.assertEqual(repeated["status"], "already_searched")
        self.assertEqual(database.get_inventory(987651).count("scrap_metal"), reward["material_quantity"])

    async def test_gathering_event_grants_material_atomically(self):
        key = coordinate_key(-3, 0)
        pending = f"world_pending_{key}_13_0"
        progress = {"flags": [pending], "scene": 0, "completed": False}
        with patch("world_service.get_story_progress", return_value=progress), \
             patch("world_service.position_from_flags", return_value=(-3, 0)):
            result = await perform_world_action(987651, "resolve_event", choice="gather")

        self.assertTrue(result["ok"])
        self.assertEqual(result["material"], "beast_hide")
        self.assertIn(result["material_quantity"], (1, 2))
        self.assertEqual(
            database.get_inventory(987651).count("beast_hide"),
            result["material_quantity"],
        )
        self.assertIn("Шкура чудовища", result["message"])

    async def test_world_search_generates_cache_and_bonus_loot(self):
        reward = coordinate_search_reward(0, 0)
        self.assertTrue(reward["container"])
        self.assertTrue(reward["container_image"].startswith("props/"))
        self.assertIn(reward["bonus_item"], database.ITEMS)
        result = await perform_world_action(987651, "search")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "searched")
        self.assertEqual(result["discovery"]["container"], reward["container"])
        self.assertEqual(result["bonus_item"], reward["bonus_item"])
        inventory = database.get_inventory(987651)
        self.assertIn(reward["material"], inventory)
        self.assertIn(reward["bonus_item"], inventory)

    async def test_world_battle_grants_region_tier_material_once(self):
        await start_world_encounter(
            987651, "world_pending_2_3_7_0", "world_event_seen_2_3_0",
            30, 20, enemy_config={"name": "Проверочный страж", "hp_multiplier": 1,
                                  "damage_multiplier": 1, "armor": 0,
                                  "loot_tier": "rare"},
        )

        def lethal_turn(player, state, action):
            state["enemy_hp"] = 0
            return state

        with patch("combat_service.battle_turn", side_effect=lethal_turn):
            result = await execute_battle_action(987651, "attack")
        self.assertEqual(result["outcome"], "victory")
        self.assertEqual(result["material"], "abyss_crystal")
        self.assertEqual(database.get_inventory(987651).count("abyss_crystal"), 1)


if __name__ == "__main__":
    unittest.main()