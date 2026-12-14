import os
import tempfile
import unittest
from unittest.mock import patch

import database
from battle import battle_turn, get_equipment_bonus, get_equipment_armor_bonus
from gear_sets import active_set_bonus, equipment_set_overview, SET_ITEMS


class GearSetBonusTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "gear_sets.db")
        database.init_db()
        database.create_player(771199, "SetTester", "cyborg", 120, 12, 8)

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    def equip_parts(self, count=5):
        for item_id in SET_ITEMS[:count]:
            if item_id not in database.get_inventory(771199):
                self.assertTrue(database.add_item(771199, item_id))
            self.assertTrue(database.equip_item(771199, item_id))
        return database.get_player(771199)

    def test_bonuses_activate_at_two_three_and_five_equipped_parts(self):
        player = self.equip_parts(1)
        result = active_set_bonus(player["equipment"])
        self.assertEqual(result["pieces"], 1)
        self.assertEqual(result["damage"], 0)
        self.assertEqual(result["armor"], 0)

        player = self.equip_parts(2)
        result = active_set_bonus(player["equipment"])
        self.assertEqual(result["damage"], 3)
        self.assertEqual(result["armor"], 0)

        player = self.equip_parts(3)
        result = active_set_bonus(player["equipment"])
        self.assertEqual(result["damage"], 3)
        self.assertEqual(result["armor"], 5)

        player = self.equip_parts(5)
        result = active_set_bonus(player["equipment"])
        self.assertEqual(result["first_hit_reduction"], 0.30)
        self.assertEqual(result["pieces"], 5)

    def test_inventory_items_do_not_count_until_equipped(self):
        for item_id in SET_ITEMS:
            self.assertTrue(database.add_item(771199, item_id))
        player = database.get_player(771199)
        result = active_set_bonus(player["equipment"])
        self.assertEqual(result["pieces"], 0)
        self.assertEqual(result["damage"], 0)

    def test_broken_piece_does_not_count_toward_set(self):
        player = self.equip_parts(5)
        flags = [f"gear_durability:{SET_ITEMS[0]}:0:160"]
        result = active_set_bonus(player["equipment"], flags)
        self.assertEqual(result["pieces"], 4)
        self.assertEqual(result["first_hit_reduction"], 0.0)

    def test_equipment_stats_include_only_active_set_thresholds(self):
        player = self.equip_parts(3)
        self.assertEqual(get_equipment_bonus(player), 13)  # starter sword 10 + set bonus 3
        self.assertGreaterEqual(get_equipment_armor_bonus(player), 5)

    def test_five_piece_egis_reduces_only_first_incoming_hit(self):
        player = self.equip_parts(5)
        state = {
            "enemy": {"name": "Проверочный страж", "hp": 100, "damage": 40,
                      "enemy_armor": 0, "reward": 0},
            "player_hp": 100, "enemy_hp": 100, "log": [],
            "skill_cooldown": 0, "enemy_turns": 0, "enemy_phase_two": False,
        }
        with patch("battle.get_equipment_bonus", return_value=0), \
             patch("battle.get_equipment_armor_bonus", return_value=0), \
             patch("battle.enemy_attack", return_value=40), \
             patch("battle.player_attack", return_value=10):
            battle_turn(player, state, "attack")
            self.assertEqual(state["player_hp"], 72)
            self.assertTrue(state["tower_regalia_guard_used"])
            self.assertTrue(any("поглощает 12 урона" in line for line in state["log"]))

            battle_turn(player, state, "attack")
            self.assertEqual(state["player_hp"], 32)

    def test_set_overview_marks_equipped_and_locked_thresholds(self):
        player = self.equip_parts(2)
        overview = equipment_set_overview(player["equipment"])[0]
        self.assertEqual(overview["equipped_pieces"], 2)
        self.assertTrue(overview["bonuses"][0]["active"])
        self.assertFalse(overview["bonuses"][1]["active"])
        self.assertEqual(overview["next_bonus"]["threshold"], 3)


if __name__ == "__main__":
    unittest.main()
