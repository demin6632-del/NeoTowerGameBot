import unittest
from unittest.mock import patch

from world import generate_tile, tile_keyboard
from world_service import perform_world_action


class LastStandardBearerTests(unittest.IsolatedAsyncioTestCase):
    def _progress(self, x, y, *flags):
        return {"scene": 0, "flags": [f"world_pos_{x}_{y}", *flags], "completed": False}

    async def test_meeting_is_locked_until_echoes_chapter_is_complete(self):
        progress = self._progress(1, -8, "winter_final_boss_done", "winter_campaign_done_14")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99301, "bearer_start")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "bearer_locked")

    async def test_start_requires_heart_and_persists_chapter_flag(self):
        progress = self._progress(1, -8, "abyss_echoes_chapter_1_done")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(99302, "bearer_start")
        self.assertTrue(result["ok"])
        self.assertEqual((result["x"], result["y"]), (3, -8))
        self.assertIn("last_bearer_started", save.call_args.args[2])

    async def test_meeting_requires_discovered_location(self):
        progress = self._progress(3, -8, "abyss_echoes_chapter_1_done", "last_bearer_started")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99303, "bearer_meet")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "bearer_location_missing")

    async def test_meeting_offers_two_questions(self):
        progress = self._progress(3, -8, "abyss_echoes_chapter_1_done",
                                  "last_bearer_started", "world_found_3_-8")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99304, "bearer_meet")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "bearer_encounter")
        self.assertEqual([choice["id"] for choice in result["choices"]], ["tower", "exit"])

    async def test_question_about_tower_is_persisted(self):
        progress = self._progress(3, -8, "abyss_echoes_chapter_1_done",
                                  "last_bearer_started", "world_found_3_-8")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(99305, "bearer_meet", choice="tower")
        self.assertTrue(result["ok"])
        self.assertEqual(result["choice"], "tower")
        self.assertIn("last_bearer_choice:tower", save.call_args.args[2])

    async def test_question_about_exit_is_persisted(self):
        progress = self._progress(3, -8, "abyss_echoes_chapter_1_done",
                                  "last_bearer_started", "world_found_3_-8")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(99306, "bearer_meet", choice="exit")
        self.assertTrue(result["ok"])
        self.assertEqual(result["choice"], "exit")
        self.assertIn("last_bearer_choice:exit", save.call_args.args[2])

    async def test_invalid_question_is_rejected(self):
        progress = self._progress(3, -8, "abyss_echoes_chapter_1_done",
                                  "last_bearer_started", "world_found_3_-8")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99307, "bearer_meet", choice="rewrite")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_bearer_choice")

    async def test_turnin_grants_reward_and_mark_once(self):
        progress = self._progress(1, -8, "abyss_echoes_chapter_1_done",
                                  "last_bearer_started", "last_bearer_choice:tower")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as grant:
            result = await perform_world_action(99308, "bearer_turnin")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "bearer_completed")
        self.assertEqual((result["xp"], result["credits"]), (220, 160))
        self.assertEqual(result["item"], "standard_bearer_mark")
        self.assertEqual(grant.call_args.args[1], "last_bearer_chapter_done")
        self.assertEqual(grant.call_args.kwargs["item"], "standard_bearer_mark")

    async def test_turnin_requires_choice(self):
        progress = self._progress(1, -8, "abyss_echoes_chapter_1_done", "last_bearer_started")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as grant:
            result = await perform_world_action(99309, "bearer_turnin")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "bearer_evidence_missing")
        grant.assert_not_called()

    def test_rendezvous_is_a_named_landmark(self):
        tile = generate_tile(3, -8)
        self.assertEqual(tile["key"], "last_standard_bearer")
        self.assertEqual(tile["name"], "Последний рубеж")

    def test_start_button_requires_completed_echoes_chapter(self):
        markup = tile_keyboard(1, -8, ["abyss_echoes_chapter_1_done"])
        callbacks = [button.callback_data for row in markup.inline_keyboard for button in row]
        self.assertIn("world:bearer_start", callbacks)


if __name__ == "__main__":
    unittest.main()
