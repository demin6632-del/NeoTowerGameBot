import unittest

from inventory import ITEMS
from world import BONUS_LOOT_POOLS, coordinate_search_reward


class WorldLootTableTests(unittest.TestCase):
    def test_every_threat_pool_is_a_valid_percentage_table(self):
        for threat, pool in BONUS_LOOT_POOLS.items():
            with self.subTest(threat=threat):
                self.assertEqual(sum(weight for _, weight in pool), 100)
                self.assertTrue(all(item_id in ITEMS for item_id, _ in pool))
                self.assertTrue(all(weight > 0 for _, weight in pool))

    def test_epic_items_can_drop_in_medium_and_high_threat_regions(self):
        for threat in (2, 3):
            with self.subTest(threat=threat):
                epic_items = {
                    item_id for item_id, _ in BONUS_LOOT_POOLS[threat]
                    if ITEMS[item_id].get("rarity") == "epic"
                }
                self.assertTrue(epic_items)

    def test_legendary_items_are_reserved_for_high_threat_regions(self):
        legendary_by_threat = {
            threat: {
                item_id for item_id, _ in pool
                if ITEMS[item_id].get("rarity") == "legendary"
                and ITEMS[item_id].get("category") != "key"
            }
            for threat, pool in BONUS_LOOT_POOLS.items()
        }
        self.assertFalse(legendary_by_threat[1])
        self.assertFalse(legendary_by_threat[2])
        self.assertEqual(
            legendary_by_threat[3],
            {"void_reaper", "void_aegis", "abyss_ring", "void_boots", "abyss_artifact"},
        )
        self.assertEqual(sum(
            weight for item_id, weight in BONUS_LOOT_POOLS[3]
            if item_id in legendary_by_threat[3]
        ), 5)

    def test_coordinate_search_roll_is_stable(self):
        first = coordinate_search_reward(123, -456)
        self.assertEqual(first, coordinate_search_reward(123, -456))


if __name__ == "__main__":
    unittest.main()
