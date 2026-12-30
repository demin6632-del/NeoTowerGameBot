import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class OneTimeRewardTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "rewards.sqlite3"
        connection = sqlite3.connect(self.db_path)
        connection.executescript(
            """
            CREATE TABLE players (
                id INTEGER PRIMARY KEY,
                xp INTEGER NOT NULL,
                level INTEGER NOT NULL,
                hp INTEGER NOT NULL,
                current_hp INTEGER NOT NULL,
                damage INTEGER NOT NULL,
                armor INTEGER NOT NULL,
                credits INTEGER NOT NULL,
                inventory TEXT NOT NULL
            );
            CREATE TABLE story_progress (
                user_id INTEGER PRIMARY KEY,
                scene INTEGER NOT NULL DEFAULT 0,
                flags TEXT NOT NULL DEFAULT '[]',
                completed INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO players VALUES (42, 490, 1, 100, 100, 20, 5, 100, 'iron_sword');
            INSERT INTO story_progress VALUES (42, 2, '["world_pending_1_2", "keep_me"]', 0);
            """
        )
        connection.commit()
        connection.close()

        def connect_test_db():
            connection = sqlite3.connect(self.db_path, timeout=30)
            connection.row_factory = sqlite3.Row
            return connection

        self.connect_patch = patch("database.connect", side_effect=connect_test_db)
        self.connect_patch.start()
        self.addCleanup(self.connect_patch.stop)

    def tearDown(self):
        self.temp_dir.cleanup()

    def read_state(self):
        connection = sqlite3.connect(self.db_path)
        try:
            player = connection.execute(
                "SELECT xp, level, hp, damage, armor, credits, inventory FROM players WHERE id=42"
            ).fetchone()
            progress = connection.execute(
                "SELECT scene, flags, completed FROM story_progress WHERE user_id=42"
            ).fetchone()
            return player, progress
        finally:
            connection.close()

    def test_reward_and_event_marker_are_committed_once_together(self):
        self.assertTrue(database.grant_reward_once(
            42, "world_event_seen_1_2_0", 20, 15,
            remove_flags=["world_pending_1_2"],
        ))
        self.assertFalse(database.grant_reward_once(
            42, "world_event_seen_1_2_0", 20, 15,
            remove_flags=["world_pending_1_2"],
        ))

        player, progress = self.read_state()
        self.assertEqual(player[:6], (510, 2, 120, 25, 8, 115))
        flags = json.loads(progress[1])
        self.assertIn("keep_me", flags)
        self.assertIn("world_event_seen_1_2_0", flags)
        self.assertNotIn("world_pending_1_2", flags)
        self.assertEqual(progress[0], 2)

    def test_invalid_reward_arguments_are_rejected_without_changes(self):
        self.assertFalse(database.grant_reward_once(42, "bad_reward", -1, 0))
        self.assertFalse(database.grant_reward_once(42, "bad_item", 0, 0, item="not_an_item"))
        player, progress = self.read_state()
        self.assertEqual(player[:6], (490, 1, 100, 20, 5, 100))
        self.assertNotIn("bad_reward", json.loads(progress[1]))
        self.assertNotIn("bad_item", json.loads(progress[1]))

    def test_stacked_material_reward_and_marker_are_committed_once_together(self):
        self.assertTrue(database.grant_reward_once(
            42, "world_found_4_2", item="scrap_metal", item_quantity=3
        ))
        self.assertFalse(database.grant_reward_once(
            42, "world_found_4_2", item="scrap_metal", item_quantity=3
        ))
        player, progress = self.read_state()
        self.assertEqual(player[6], "iron_sword,scrap_metal,scrap_metal,scrap_metal")
        self.assertIn("world_found_4_2", json.loads(progress[1]))

    def test_invalid_item_quantity_is_rejected_without_changes(self):
        self.assertFalse(database.grant_reward_once(
            42, "bad_quantity", item="scrap_metal", item_quantity=0
        ))
        self.assertFalse(database.grant_reward_once(
            42, "bad_equipment_stack", item="iron_sword", item_quantity=2
        ))
        player, progress = self.read_state()
        self.assertEqual(player[6], "iron_sword")
        self.assertNotIn("bad_quantity", json.loads(progress[1]))
        self.assertNotIn("bad_equipment_stack", json.loads(progress[1]))

    def test_required_key_is_consumed_atomically_with_chest_reward(self):
        connection = sqlite3.connect(self.db_path)
        connection.execute("UPDATE players SET inventory=? WHERE id=42", ("iron_sword,common_key",))
        connection.commit()
        connection.close()

        self.assertTrue(database.grant_reward_once(
            42, "world_chest_done_0_0", 20, 15,
            item="scrap_metal", item_quantity=2,
            consume_item="common_key",
        ))
        player, progress = self.read_state()
        self.assertEqual(player[6], "iron_sword,scrap_metal,scrap_metal")
        self.assertIn("world_chest_done_0_0", json.loads(progress[1]))

    def test_missing_required_key_cannot_consume_or_grant_reward(self):
        self.assertFalse(database.grant_reward_once(
            42, "world_chest_done_0_0", 20, 15,
            item="scrap_metal", consume_item="common_key",
        ))
        player, progress = self.read_state()
        self.assertEqual(player[6], "iron_sword")
        self.assertNotIn("world_chest_done_0_0", json.loads(progress[1]))

    def test_item_reward_and_marker_are_committed_once_together(self):
        self.assertTrue(database.grant_reward_once(
            42, "quest_potion_rewarded", item="health_potion"
        ))
        self.assertFalse(database.grant_reward_once(
            42, "quest_potion_rewarded", item="health_potion"
        ))

        player, progress = self.read_state()
        self.assertEqual(player[6], "iron_sword,health_potion")
        self.assertIn("quest_potion_rewarded", json.loads(progress[1]))


if __name__ == "__main__":
    unittest.main()
