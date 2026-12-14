import os
import tempfile
import unittest

import database
from boss_system import (
    BOSS_PROFILES,
    boss_loot_for_floor,
    boss_recipe_unlocks_for_floor,
)
from crafting_service import craft_item
from inventory import ITEMS


class BossRewardTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "boss_rewards.db")
        database.init_db()
        database.create_player(882211, "BossTester", "cyborg", 120, 12, 8)

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    def test_every_floor_has_its_own_registered_boss_trophy(self):
        self.assertEqual(set(BOSS_PROFILES), set(range(1, 11)))
        drops = [boss_loot_for_floor(floor) for floor in range(1, 11)]
        self.assertEqual(len(set(drops)), 10)
        self.assertTrue(all(item in ITEMS and ITEMS[item].get("stackable") for item in drops))

    def test_boss_unlocks_only_the_matching_rare_forge_recipe(self):
        self.assertEqual(boss_recipe_unlocks_for_floor(1), ["recipe_unlocked:ash_maw_helm"])
        self.assertEqual(boss_recipe_unlocks_for_floor(9), ["recipe_unlocked:dragonheart_ring"])
        self.assertEqual(boss_recipe_unlocks_for_floor(2), [])
        self.assertEqual(boss_recipe_unlocks_for_floor(10), [])

    def test_boss_trophy_and_recipe_unlock_are_granted_atomically(self):
        trophy = boss_loot_for_floor(1)
        unlock = boss_recipe_unlocks_for_floor(1)[0]
        self.assertFalse(craft_item(882211, "ash_maw_helm")["ok"])
        self.assertTrue(database.grant_reward_once(
            882211, "tower-room:test-boss-floor-1", 50, 25,
            extra_items=[trophy], extra_flags=[unlock],
        ))
        self.assertIn(trophy, database.get_inventory(882211))
        self.assertTrue(database.add_item(882211, "iron_ore"))
        self.assertTrue(database.add_item(882211, "iron_ore"))
        self.assertTrue(database.add_item(882211, "iron_ore"))
        self.assertTrue(database.add_item(882211, "arcane_dust"))
        self.assertTrue(database.add_item(882211, "arcane_dust"))
        crafted = craft_item(882211, "ash_maw_helm")
        self.assertTrue(crafted["ok"])
        self.assertIn("ash_maw_helm", database.get_inventory(882211))
        self.assertFalse(craft_item(882211, "ash_maw_helm")["ok"])

    def test_replaying_boss_reward_does_not_duplicate_trophy(self):
        trophy = boss_loot_for_floor(3)
        self.assertTrue(database.grant_reward_once(
            882211, "tower-room:test-boss-floor-3", extra_items=[trophy]
        ))
        self.assertFalse(database.grant_reward_once(
            882211, "tower-room:test-boss-floor-3", extra_items=[trophy]
        ))
        self.assertEqual(database.get_inventory(882211).count(trophy), 1)


if __name__ == "__main__":
    unittest.main()
