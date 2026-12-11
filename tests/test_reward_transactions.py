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
            INSERT INTO players VALUES (42, 490, 1, 100, 20, 5, 100, 'iron_sword');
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

    def test_rare_materials_can_stack_from_separate_one_time_events(self):
        self.assertTrue(database.grant_reward_once(
            42, "rare_crystal_1", item="abyss_crystal"
        ))
        self.assertTrue(database.grant_reward_once(
            42, "rare_crystal_2", item="abyss_crystal"
        ))
        player, progress = self.read_state()
        self.assertEqual(player[6], "iron_sword,abyss_crystal,abyss_crystal")
        flags = json.loads(progress[1])
        self.assertIn("rare_crystal_1", flags)
        self.assertIn("rare_crystal_2", flags)

    def test_story_status_flag_is_consumed_once_without_dropping_other_flags(self):
        self.assertTrue(database.consume_story_flag_once(42, "keep_me"))
        self.assertFalse(database.consume_story_flag_once(42, "keep_me"))
        player, progress = self.read_state()
        flags = json.loads(progress[1])
        self.assertNotIn("keep_me", flags)
        self.assertIn("world_pending_1_2", flags)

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
