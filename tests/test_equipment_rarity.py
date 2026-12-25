import unittest

from miniapp import serialize_inventory
from inventory import ITEMS
from shop_catalog import serialize_shop_catalog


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

    def test_every_item_has_a_supported_rarity(self):
        allowed = {"common", "uncommon", "rare", "epic", "legendary"}
        self.assertTrue(ITEMS)
        for item_id, item in ITEMS.items():
            self.assertIn(item.get("rarity"), allowed, item_id)
            self.assertTrue(item.get("rarity_label"), item_id)

    def test_shop_catalog_exposes_item_rarity(self):
        catalog = {item["id"]: item for item in serialize_shop_catalog([])}
        for item_id, item in ITEMS.items():
            if item_id in catalog:
                self.assertEqual(catalog[item_id]["rarity"], item["rarity"])
                self.assertEqual(catalog[item_id]["rarity_label"], item["rarity_label"])

    def test_unmatched_equipment_slot_has_no_comparison(self):
        items = serialize_inventory(["abyss_blade"], "")
        self.assertIsNone(items[0]["equipped_item_name"])
        self.assertIsNone(items[0]["damage_diff"])


if __name__ == "__main__":
    unittest.main()
