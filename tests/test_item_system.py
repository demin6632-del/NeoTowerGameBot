import os
import tempfile
import unittest

import database
from inventory import ITEMS, inventory_text
from tower_run_service import start_tower_run, tower_room_loot


class ItemSystemTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "items.db")
        database.init_db()
        database.create_player(771122, "ItemTester", "cyborg", 120, 12, 8)

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    def test_stackable_materials_can_be_added_repeatedly(self):
        self.assertTrue(database.add_item(771122, "iron_ore"))
        self.assertTrue(database.add_item(771122, "iron_ore"))
        self.assertEqual(database.get_inventory(771122).count("iron_ore"), 2)
        self.assertIn("×2", inventory_text(database.get_inventory(771122)))

    def test_non_stackable_equipment_remains_unique(self):
        self.assertTrue(database.add_item(771122, "steel_sword"))
        self.assertFalse(database.add_item(771122, "steel_sword"))
        self.assertEqual(database.get_inventory(771122).count("steel_sword"), 1)

    def test_healing_consumable_restores_hp_and_is_consumed_once(self):
        database.update_current_hp(771122, 20)
        self.assertTrue(database.add_item(771122, "greater_health_potion"))
        result = database.use_consumable(771122, "greater_health_potion")
        self.assertTrue(result["ok"])
        self.assertEqual(result["healed"], 75)
        self.assertEqual(database.get_player(771122)["current_hp"], 95)
        self.assertNotIn("greater_health_potion", database.get_inventory(771122))
        repeated = database.use_consumable(771122, "greater_health_potion")
        self.assertFalse(repeated["ok"])
        self.assertEqual(repeated["error"], "item_not_owned")

    def test_consumable_does_not_overheal_and_is_not_consumed_at_full_hp(self):
        self.assertTrue(database.add_item(771122, "health_potion"))
        result = database.use_consumable(771122, "health_potion")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "hp_full")
        self.assertIn("health_potion", database.get_inventory(771122))

    def test_tower_loot_pool_only_returns_registered_items(self):
        run = start_tower_run(771122, 1)["run"]
        room = dict(run["rooms"][2], type="secret")
        item = tower_room_loot(run, room, "search")
        self.assertIn(item, ITEMS)
        self.assertTrue(ITEMS[item].get("stackable") or ITEMS[item]["type"] == "consumable")


if __name__ == "__main__":
    unittest.main()
