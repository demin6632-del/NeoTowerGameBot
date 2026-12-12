import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class AlphaTesterRewardTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "alpha-rewards.sqlite")
        self.url_patch = patch.object(database, "DATABASE_URL", None)
        self.path_patch = patch.object(database, "DATABASE", self.db_path)
        self.url_patch.start()
        self.path_patch.start()
        database.init_db()
        database.create_player(7001, "Tester", "Воин", 100, 10, 5)
        database.set_alpha_tester(7001, -100123, active=True)

    def tearDown(self):
        self.path_patch.stop()
        self.url_patch.stop()
        self.temp_dir.cleanup()

    def test_first_reward_requires_all_activity_thresholds(self):
        dates = ["2026-12-01", "2026-12-02", "2026-12-02",
                 "2026-12-02", "2026-12-02", "2026-12-02"]
        with patch("database.time.strftime", side_effect=dates):
            database.record_alpha_test_activity(7001, "battle")
            database.record_alpha_test_activity(7001, "battle")
            database.record_alpha_test_activity(7001, "battle")
            database.record_alpha_test_activity(7001, "search")
            database.record_alpha_test_activity(7001, "search")
            result = database.record_alpha_test_activity(7001, "feedback")

        self.assertEqual(len(result["earned"]), 1)
        self.assertEqual(result["earned"][0]["id"], "first_steps")
        player = database.get_player(7001)
        self.assertEqual(player["credits"], 250)
        self.assertEqual(player["xp"], 100)
        self.assertIn("health_potion", database.get_inventory(7001))
        self.assertEqual(result["progress"]["active_days"], 2)

    def test_reward_is_not_granted_twice(self):
        dates = ["2026-12-01", "2026-12-02", "2026-12-02",
                 "2026-12-02", "2026-12-02", "2026-12-02", "2026-12-03"]
        with patch("database.time.strftime", side_effect=dates):
            for activity in ("battle", "battle", "battle", "search", "search", "feedback"):
                database.record_alpha_test_activity(7001, activity)
            second = database.record_alpha_test_activity(7001, "battle")

        self.assertEqual(second["earned"], [])
        self.assertEqual(database.get_player(7001)["credits"], 250)

    def test_unknown_activity_is_ignored(self):
        result = database.record_alpha_test_activity(7001, "start")
        self.assertFalse(result["ok"])
        self.assertEqual(result["earned"], [])

    def test_ordinary_player_cannot_progress_or_receive_alpha_rewards(self):
        database.set_alpha_tester(7001, -100123, active=False)
        result = database.record_alpha_test_activity(7001, "battle")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "not_alpha_tester")
        self.assertEqual(result["earned"], [])
        self.assertEqual(database.get_player(7001)["credits"], 0)

    def test_only_registered_alpha_tester_can_progress(self):
        database.set_alpha_tester(7002, -100123, active=True)
        database.create_player(7002, "Alpha", "Воин", 100, 10, 5)
        result = database.record_alpha_test_activity(7002, "battle")
        self.assertTrue(result["ok"])
        self.assertEqual(result["progress"]["battles"], 1)


if __name__ == "__main__":
    unittest.main()
