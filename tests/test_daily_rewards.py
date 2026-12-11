import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class DailyRewardAtomicityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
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
                credits INTEGER NOT NULL
            );
            CREATE TABLE daily_rewards (
                user_id INTEGER PRIMARY KEY,
                day_key TEXT NOT NULL
            );
            INSERT INTO players VALUES (42, 0, 1, 100, 100, 20, 5, 0);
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

    def read_player(self):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(
                "SELECT xp, credits FROM players WHERE id=42"
            ).fetchone()
        finally:
            connection.close()

    def test_same_day_reward_is_granted_only_once(self):
        self.assertTrue(database.claim_daily_reward(42, "2026-12-10", 50, 250))
        self.assertFalse(database.claim_daily_reward(42, "2026-12-10", 50, 250))
        self.assertEqual(self.read_player(), (50, 250))

    def test_reward_can_be_claimed_again_on_a_new_day(self):
        self.assertTrue(database.claim_daily_reward(42, "2026-12-10", 50, 250))
        self.assertTrue(database.claim_daily_reward(42, "2026-12-11", 50, 250))
        self.assertEqual(self.read_player(), (100, 500))


if __name__ == "__main__":
    unittest.main()
