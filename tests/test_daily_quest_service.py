import unittest

from daily_quest_service import daily_kind, daily_progress


class DailyQuestServiceTests(unittest.TestCase):
    def test_rotation_is_stable_for_player_and_day(self):
        self.assertEqual(daily_kind(42, "2026-12-13"), daily_kind(42, "2026-12-13"))
        self.assertIn(daily_kind(42, "2026-12-14"), {"survey", "gather", "hunt"})

    def test_progress_is_scoped_to_utc_day(self):
        kind = daily_kind(42, "2026-12-13")
        flags = ["daily_world_progress:2026-12-13:{}:one".format(kind)]
        self.assertEqual(daily_progress(42, "2026-12-13", flags)["current"], 1)
        self.assertEqual(daily_progress(42, "2026-12-14", flags)["current"], 0)

    def test_completion_marker_is_respected(self):
        state = daily_progress(42, "2026-12-13", ["daily_world_done:2026-12-13"])
        self.assertTrue(state["completed"])


if __name__ == "__main__":
    unittest.main()
