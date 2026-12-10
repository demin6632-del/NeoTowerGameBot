import unittest

from miniapp import serialize_inventory


class EquipmentSerializationTests(unittest.TestCase):
    def test_inventory_includes_rarity_and_comparison_to_equipped_item(self):
        items = serialize_inventory(
            ["iron_sword", "steel_sword", "steel_armor"],
            "iron_sword,steel_armor",
        )
        by_id = {item["id"]: item for item in items}

        self.assertEqual(by_id["iron_sword"]["rarity"], "common")
        self.assertTrue(by_id["iron_sword"]["equipped"])
        self.assertEqual(by_id["steel_sword"]["rarity_label"], "НЕОБЫЧНЫЙ")
        self.assertEqual(by_id["steel_sword"]["equipped_item_name"], "⚔️ Железный меч")
        self.assertEqual(by_id["steel_sword"]["damage_diff"], 8)
        self.assertEqual(by_id["steel_armor"]["armor_diff"], 0)

    def test_unmatched_equipment_slot_has_no_comparison(self):
        items = serialize_inventory(["abyss_blade"], "")
        self.assertIsNone(items[0]["equipped_item_name"])
        self.assertIsNone(items[0]["damage_diff"])


if __name__ == "__main__":
    unittest.main()
