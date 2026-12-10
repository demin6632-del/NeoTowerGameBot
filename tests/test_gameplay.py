import os
import tempfile
import unittest

import database
from battle import battle_turn, start_battle
from heroes import HEROES


class GameplayTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "test.db")
        database.init_db()
        hero = HEROES["cyborg"]
        database.create_player(12345, "Tester", "cyborg", hero["hp"], hero["damage"], hero["armor"])

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    def test_enemy_has_display_name_and_floor_name(self):
        player = database.get_player(12345)
        state = start_battle(player, 1)
        self.assertEqual(state["enemy"]["name"], "🧟 Умертвие")
        self.assertEqual(state["enemy"]["floor_name"], "Граница забытых земель")
        self.assertGreater(state["enemy_hp"], 0)

    def test_combat_health_never_goes_below_zero(self):
        player = database.get_player(12345)
        state = start_battle(player, 1)
        state["enemy_hp"] = 1
        state = battle_turn(player, state, "attack")
        self.assertEqual(state["enemy_hp"], 0)
        self.assertGreaterEqual(state["player_hp"], 0)

    def test_daily_reward_can_only_be_claimed_once_per_day(self):
        self.assertTrue(database.claim_daily_reward(12345, "2026-10-09"))
        self.assertFalse(database.claim_daily_reward(12345, "2026-10-09"))
        player = database.get_player(12345)
        self.assertEqual(player["xp"], 50)
        self.assertEqual(player["credits"], 250)

    def test_tower_completion_is_persisted(self):
        database.complete_tower(12345)
        self.assertEqual(database.get_player(12345)["tower_cleared"], 1)

    def test_battle_victory_rewards_are_applied_only_once(self):
        initial = database.get_player(12345)
        state = {"battle_id": "battle-reward-once", "enemy_hp": 0}
        database.save_battle_session(12345, state)

        self.assertTrue(database.complete_battle_victory(12345, "battle-reward-once", 1, 10, 500, 250))
        self.assertFalse(database.complete_battle_victory(12345, "battle-reward-once", 1, 10, 500, 250))

        player = database.get_player(12345)
        self.assertEqual(player["xp"], 500)
        self.assertEqual(player["level"], 2)
        self.assertEqual(player["credits"], 250)
        self.assertEqual(player["floor"], 2)
        self.assertEqual(player["hp"], initial["hp"] + 20)
        self.assertEqual(player["damage"], initial["damage"] + 5)
        self.assertEqual(player["armor"], initial["armor"] + 3)
        self.assertIsNone(database.get_battle_session(12345))

    def test_battle_material_drop_is_saved_and_not_duplicated_on_retry(self):
        item = "scrap_metal"
        self.assertTrue(database.complete_battle_victory(
            12345, "battle-material-once", 1, 10, 100, 50, item
        ))
        self.assertFalse(database.complete_battle_victory(
            12345, "battle-material-once", 1, 10, 100, 50, item
        ))

        inventory = database.get_inventory(12345)
        self.assertEqual(inventory.count(item), 1)
        player = database.get_player(12345)
        self.assertEqual(player["xp"], 100)
        self.assertEqual(player["credits"], 50)

    def test_level_up_increases_combat_stats(self):
        database.add_reward(12345, 500, 100)
        player = database.get_player(12345)
        self.assertEqual(player["level"], 2)
        self.assertEqual(player["xp"], 500)
        self.assertEqual(player["credits"], 100)
        self.assertEqual(player["hp"], HEROES["cyborg"]["hp"] + 20)
        self.assertEqual(player["damage"], HEROES["cyborg"]["damage"] + 5)
        self.assertEqual(player["armor"], HEROES["cyborg"]["armor"] + 3)

    def test_consumable_cannot_be_equipped(self):
        self.assertTrue(database.add_item(12345, "health_potion"))
        self.assertFalse(database.equip_item(12345, "health_potion"))

    def test_equipment_changes_combat_bonuses(self):
        from battle import get_equipment_bonus, get_equipment_armor_bonus
        self.assertTrue(database.equip_item(12345, "iron_sword"))
        self.assertTrue(database.add_item(12345, "steel_armor"))
        self.assertTrue(database.equip_item(12345, "steel_armor"))
        player = database.get_player(12345)
        self.assertEqual(get_equipment_bonus(player), 10)
        self.assertEqual(get_equipment_armor_bonus(player), 10)

    def test_battle_session_survives_database_reload(self):
        from tower import TOWER
        state = {
            "enemy": {**TOWER[1], "name": TOWER[1]["enemy"], "floor_name": TOWER[1]["name"]},
            "player_hp": 150,
            "enemy_hp": 60,
            "log": ["test"],
        }
        database.save_battle_session(12345, state)
        self.assertEqual(database.get_battle_session(12345), state)

    def test_real_battle_state_survives_restart_with_turn_metadata(self):
        player = database.get_player(12345)
        state = start_battle(player, 1)
        state["battle_id"] = "restart-test-battle"
        state["player_hp"] -= 17
        state["enemy_hp"] -= 23
        state["skill_cooldown"] = 1
        state["enemy_turns"] = 4
        state["log"] = ["⚔️ Проверочный ход"]

        database.save_battle_session(12345, state)
        restored = database.get_battle_session(12345)

        self.assertEqual(restored, state)
        self.assertEqual(restored["battle_id"], "restart-test-battle")
        self.assertEqual(restored["player_hp"], state["player_hp"])
        self.assertEqual(restored["enemy_hp"], state["enemy_hp"])
        self.assertEqual(restored["skill_cooldown"], 1)
        self.assertEqual(restored["enemy_turns"], 4)

    def test_corrupted_json_battle_session_is_removed_safely(self):
        connection = database.connect()
        try:
            connection.execute(
                "INSERT INTO battle_sessions(user_id, state, updated_at) VALUES(?,?,?)",
                (12345, "{not-valid-json", 1),
            )
            connection.commit()
        finally:
            connection.close()

        self.assertIsNone(database.get_battle_session(12345))
        connection = database.connect()
        try:
            row = connection.execute(
                "SELECT user_id FROM battle_sessions WHERE user_id=?",
                (12345,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNone(row)


    def test_read_only_battle_lookup_does_not_delete_corrupted_session(self):
        connection = database.connect()
        try:
            connection.execute(
                "INSERT INTO battle_sessions(user_id, state, updated_at) VALUES(?,?,?)",
                (12345, "{not-valid-json", 1),
            )
            connection.commit()
        finally:
            connection.close()

        self.assertIsNone(database.get_battle_session(12345, cleanup_invalid=False))
        connection = database.connect()
        try:
            row = connection.execute(
                "SELECT user_id FROM battle_sessions WHERE user_id=?",
                (12345,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)

    def test_incomplete_battle_session_is_not_resumed(self):
        database.save_battle_session(12345, {"player_hp": 100, "enemy_hp": 50})
        self.assertIsNone(database.get_battle_session(12345))

    def test_tower_encounters_are_ordered_and_increasing(self):
        from tower import MAX_FLOOR, TOWER
        self.assertEqual(MAX_FLOOR, 10)
        self.assertEqual(sorted(TOWER), list(range(1, 11)))
        for floor in range(2, MAX_FLOOR + 1):
            self.assertGreater(TOWER[floor]["hp"], TOWER[floor - 1]["hp"])
        self.assertTrue(all(row["damage"] > 0 and row["reward"] > 0 for row in TOWER.values()))

    def test_all_heroes_can_clear_tower_with_equipment_and_supplies(self):
        import random
        from tower import MAX_FLOOR, TOWER

        for index, (hero_key, hero) in enumerate(HEROES.items(), start=1):
            user_id = 20000 + index
            database.create_player(
                user_id, f"Tester{index}", hero_key,
                hero["hp"], hero["damage"], hero["armor"]
            )
            database.add_reward(user_id, 0, 5000)
            self.assertTrue(database.add_item(user_id, "steel_armor"))
            self.assertTrue(database.equip_item(user_id, "steel_armor"))
            for _ in range(30):
                self.assertTrue(database.add_item(user_id, "health_potion"))

            random.seed(100 + index)
            for floor in range(1, MAX_FLOOR + 1):
                player = database.get_player(user_id)
                state = start_battle(player, floor)
                potions_left = len([item for item in database.get_inventory(user_id) if item == "health_potion"])
                turns = 0
                while state["player_hp"] > 0 and state["enemy_hp"] > 0 and turns < 250:
                    if state["player_hp"] <= int(player["hp"] * 0.45) and potions_left:
                        self.assertTrue(database.remove_item(user_id, "health_potion"))
                        potions_left -= 1
                        action = "potion"
                    elif int(state.get("skill_cooldown", 0)) == 0:
                        action = "skill"
                    else:
                        action = "attack"
                    state = battle_turn(player, state, action)
                    turns += 1

                self.assertGreater(
                    state["player_hp"], 0,
                    f"{hero_key} could not survive floor {floor} with armor and 30 potions"
                )
                self.assertEqual(state["enemy_hp"], 0, f"{hero_key} did not clear floor {floor}")
                database.add_reward(user_id, 100 + floor * 25, TOWER[floor]["reward"])
                if floor < MAX_FLOOR:
                    database.next_floor(user_id)
                else:
                    database.complete_tower(user_id)

            self.assertEqual(database.get_player(user_id)["tower_cleared"], 1)


if __name__ == "__main__":
    unittest.main()
