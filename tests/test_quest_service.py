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
        self.assertEqual(quest["progress"], {"current": 0, "total": 3})

    def test_archive_quest_tracks_both_steps_without_new_database_state(self):
        progress = {**self.progress, "flags": ["quest_archive_started", "world_looted_sunken_archive"]}
        result = build_quest_log(self.player, progress)
        quest = next(q for q in result["quests"] if q["id"] == "archive_help")
        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], {"current": 1, "total": 3})
        self.assertIn("Шепчущем лесу", quest["objective"])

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


    def test_scout_and_keeper_quests_reflect_acceptance_and_world_progress(self):
        progress = {**self.progress, "flags": [
            "quest_scout_started", "world_found_1_0",
            "quest_keeper_started",
        ]}
        result = build_quest_log(self.player, progress)
        by_id = {quest["id"]: quest for quest in result["quests"]}
        self.assertEqual(by_id["scout_traces"]["status"], "active")
        self.assertEqual(by_id["scout_traces"]["progress"], {"current": 1, "total": 3})
        self.assertIn("Кладбище безымянных", by_id["scout_traces"]["objective"])
        self.assertEqual(by_id["keeper_seal"]["status"], "active")
        self.assertEqual(by_id["keeper_seal"]["progress"], {"current": 0, "total": 3})

    def test_mire_quest_tracks_acceptance_search_and_completion(self):
        active = {**self.progress, "flags": ["quest_mire_started", "world_found_-1_0"]}
        result = build_quest_log(self.player, active)
        quest = next(q for q in result["quests"] if q["id"] == "mire_signal")
        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], {"current": 1, "total": 3})
        self.assertIn("Затонувшем архиве", quest["objective"])

        completed = {**self.progress, "flags": ["quest_mire_done"]}
        result = build_quest_log(self.player, completed)
        quest = next(q for q in result["quests"] if q["id"] == "mire_signal")
        self.assertEqual(quest["status"], "completed")

    def test_observatory_quest_tracks_acceptance_search_and_completion(self):
        active = {**self.progress, "flags": ["quest_observatory_started", "world_found_2_0"]}
        result = build_quest_log(self.player, active)
        quest = next(q for q in result["quests"] if q["id"] == "observatory_map")
        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], {"current": 1, "total": 3})
        self.assertIn("Шепчущем лесу", quest["objective"])

        completed = {**self.progress, "flags": ["quest_observatory_done"]}
        result = build_quest_log(self.player, completed)
        quest = next(q for q in result["quests"] if q["id"] == "observatory_map")
        self.assertEqual(quest["status"], "completed")

    def test_watchfire_chain_tracks_three_prerequisites_and_report(self):
        partial = {**self.progress, "flags": ["quest_archive_done", "quest_scout_done"]}
        result = build_quest_log(self.player, partial)
        quest = next(q for q in result["quests"] if q["id"] == "watchfire_chain")
        self.assertEqual(quest["status"], "available")
        self.assertEqual(quest["progress"], {"current": 2, "total": 4})
        self.assertIn("поручение Иары", quest["objective"])

        ready = {**self.progress, "flags": [
            "quest_archive_done", "quest_scout_done", "quest_mire_done"
        ]}
        result = build_quest_log(self.player, ready)
        quest = next(q for q in result["quests"] if q["id"] == "watchfire_chain")
        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], {"current": 3, "total": 4})
        self.assertIn("Вернись к Марте", quest["objective"])

        completed = {**ready, "flags": ready["flags"] + ["quest_watchfire_chain_done"]}
        result = build_quest_log(self.player, completed)
        quest = next(q for q in result["quests"] if q["id"] == "watchfire_chain")
        self.assertEqual(quest["status"], "completed")
        self.assertEqual(quest["progress"], {"current": 4, "total": 4})

    def test_new_npc_quests_show_completed_state_from_existing_flags(self):
        progress = {**self.progress, "flags": ["quest_scout_done", "quest_keeper_done"]}
        result = build_quest_log(self.player, progress)
        by_id = {quest["id"]: quest for quest in result["quests"]}
        self.assertEqual(by_id["scout_traces"]["status"], "completed")
        self.assertEqual(by_id["keeper_seal"]["status"], "completed")


    def test_endless_contract_appears_in_journal_and_tracks_exploration(self):
        active_flag = "endless_job_active:marta:2:4:-3"
        active = {**self.progress, "flags": ["quest_archive_done", active_flag]}
        result = build_quest_log(self.player, active)
        quest = next(q for q in result["quests"] if q["id"] == "endless_job")
        self.assertEqual(quest["status"], "active")
        self.assertIn("4 : -3", quest["objective"])
        self.assertEqual(quest["progress"], {"current": 0, "total": 1})

        explored = {**active, "flags": active["flags"] + ["world_found_4_-3"]}
        result = build_quest_log(self.player, explored)
        quest = next(q for q in result["quests"] if q["id"] == "endless_job")
        self.assertIn("цель достигнута", quest["objective"])
        self.assertEqual(quest["progress"], {"current": 1, "total": 1})

    def test_hidden_quest_is_not_shown_until_discovered(self):
        hidden = build_quest_log(self.player, self.progress)
        self.assertNotIn("silent_name", [quest["id"] for quest in hidden["quests"]])

        discovered = build_quest_log(self.player, {
            **self.progress, "flags": ["quest_silent_name_started"]
        })
        quest = next(q for q in discovered["quests"] if q["id"] == "silent_name")
        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], {"current": 1, "total": 2})

    def test_quests_expose_difficulty_type_and_stage_metadata(self):
        result = build_quest_log(self.player, self.progress)
        by_id = {quest["id"]: quest for quest in result["quests"]}

        self.assertEqual(by_id["watchfire_chain"]["difficulty"], "legendary")
        self.assertEqual(by_id["watchfire_chain"]["difficulty_label"], "Легендарная")
        self.assertEqual(by_id["watchfire_chain"]["quest_type"], "chain")
        self.assertEqual(by_id["watchfire_chain"]["stage_label"], "Предусмотрено этапов: 4")
        self.assertEqual(by_id["story_first_episode"]["quest_type"], "main")
        self.assertEqual(by_id["daily_reward"]["difficulty"], "easy")
        self.assertTrue(all(quest.get("difficulty_label") for quest in result["quests"]))

    def test_active_multistage_quest_shows_current_stage_and_completion_is_preserved(self):
        active = {**self.progress, "flags": [
            "quest_archive_started", "world_looted_sunken_archive"
        ]}
        result = build_quest_log(self.player, active)
        archive = next(q for q in result["quests"] if q["id"] == "archive_help")
        self.assertEqual(archive["stage_label"], "Этап 2 из 3")

        completed = {**self.progress, "flags": [
            "quest_archive_started", "quest_archive_done"
        ]}
        result = build_quest_log(self.player, completed)
        archive = next(q for q in result["quests"] if q["id"] == "archive_help")
        self.assertEqual(archive["stage_label"], "Все этапы завершены")


    def test_active_quest_progress_counts_two_exploration_stages_and_final_report(self):
        progress = {**self.progress, "flags": [
            "quest_archive_started", "world_looted_sunken_archive", "world_found_1_0"
        ]}
        result = build_quest_log(self.player, progress)
        quest = next(q for q in result["quests"] if q["id"] == "archive_help")
        self.assertEqual(quest["progress"], {"current": 2, "total": 3})
        self.assertIn("Вернись к Марте", quest["objective"])
        self.assertEqual(quest["stage_label"], "Этап 3 из 3")

    def test_hidden_quest_completion_is_persisted_in_existing_flags(self):
        result = build_quest_log(self.player, {
            **self.progress,
            "flags": ["quest_silent_name_started", "quest_silent_name_done"],
        })
        quest = next(q for q in result["quests"] if q["id"] == "silent_name")
        self.assertEqual(quest["status"], "completed")
        self.assertEqual(quest["progress"], {"current": 2, "total": 2})


if __name__ == "__main__":
    unittest.main()
