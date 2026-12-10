import unittest

from quest_service import build_quest_log


class QuestJournalTests(unittest.TestCase):
    def setUp(self):
        self.player = {"floor": 1, "credits": 120, "tower_cleared": False}
        self.progress = {"scene": 0, "flags": [], "completed": False}

    def test_archive_quest_is_available_before_acceptance(self):
        result = build_quest_log(self.player, self.progress)
        quest = next(q for q in result["quests"] if q["id"] == "archive_help")
        self.assertEqual(quest["status"], "available")
        self.assertEqual(quest["progress"], {"current": 0, "total": 2})

    def test_archive_quest_tracks_both_steps_without_new_database_state(self):
        progress = {**self.progress, "flags": ["quest_archive_started", "world_looted_sunken_archive"]}
        result = build_quest_log(self.player, progress)
        quest = next(q for q in result["quests"] if q["id"] == "archive_help")
        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], {"current": 1, "total": 2})
        self.assertIn("Вернись к Марте", quest["objective"])

    def test_completed_archive_quest_is_preserved(self):
        progress = {**self.progress, "flags": ["quest_archive_started", "quest_archive_done"]}
        result = build_quest_log(self.player, progress)
        quest = next(q for q in result["quests"] if q["id"] == "archive_help")
        self.assertEqual(quest["status"], "completed")
        self.assertEqual(result["completed_count"], 1)

    def test_daily_reward_and_credit_goal_are_derived_from_current_state(self):
        player = {**self.player, "credits": 650}
        result = build_quest_log(player, self.progress, "2026-12-10", "2026-12-10")
        by_id = {q["id"]: q for q in result["quests"]}
        self.assertEqual(by_id["daily_reward"]["status"], "completed")
        self.assertEqual(by_id["five_hundred_credits"]["progress"]["current"], 500)


if __name__ == "__main__":
    unittest.main()
