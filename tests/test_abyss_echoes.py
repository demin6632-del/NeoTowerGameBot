import unittest
from unittest.mock import patch

from world import generate_tile, tile_keyboard
from world_service import perform_world_action


class AbyssEchoesChapterTests(unittest.IsolatedAsyncioTestCase):
    def _progress(self, x, y, *flags):
        return {"scene": 0, "flags": [f"world_pos_{x}_{y}", *flags], "completed": False}

    async def test_chapter_is_locked_until_winter_campaign_and_boss_are_complete(self):
        progress = self._progress(1, -8, "winter_final_boss_done")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99201, "echo_start")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "echoes_locked")

    async def test_chapter_start_persists_flag_and_points_to_rift(self):
        progress = self._progress(1, -8, "winter_final_boss_done", "winter_campaign_done_14")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(99202, "echo_start")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "echoes_started")
        self.assertEqual((result["x"], result["y"]), (2, -8))
        self.assertIn("abyss_echoes_started", save.call_args.args[2])

    async def test_investigation_requires_coordinate_discovery(self):
        progress = self._progress(2, -8, "winter_final_boss_done",
                                  "winter_campaign_done_14", "abyss_echoes_started")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99203, "echo_investigate")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "echoes_rift_not_found")

    async def test_investigation_offers_two_choices_after_discovery(self):
        progress = self._progress(2, -8, "winter_final_boss_done",
                                  "winter_campaign_done_14", "abyss_echoes_started",
                                  "world_found_2_-8")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99204, "echo_investigate")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "echoes_choice")
        self.assertEqual([choice["id"] for choice in result["choices"]], ["listen", "seal"])

    async def test_listen_choice_is_persisted(self):
        progress = self._progress(2, -8, "winter_final_boss_done",
                                  "winter_campaign_done_14", "abyss_echoes_started",
                                  "world_found_2_-8")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(99205, "echo_investigate", choice="listen")
        self.assertTrue(result["ok"])
        self.assertEqual(result["choice"], "listen")
        self.assertIn("abyss_echoes_choice:listen", save.call_args.args[2])

    async def test_seal_choice_is_persisted(self):
        progress = self._progress(2, -8, "winter_final_boss_done",
                                  "winter_campaign_done_14", "abyss_echoes_started",
                                  "world_found_2_-8")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(99206, "echo_investigate", choice="seal")
        self.assertTrue(result["ok"])
        self.assertEqual(result["choice"], "seal")
        self.assertIn("abyss_echoes_choice:seal", save.call_args.args[2])

    async def test_invalid_choice_is_rejected(self):
        progress = self._progress(2, -8, "winter_final_boss_done",
                                  "winter_campaign_done_14", "abyss_echoes_started",
                                  "world_found_2_-8")
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99207, "echo_investigate", choice="rewrite")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_echoes_choice")

    async def test_turnin_grants_reward_and_fragment_once(self):
        progress = self._progress(1, -8, "winter_final_boss_done",
                                  "winter_campaign_done_14", "abyss_echoes_started",
                                  "abyss_echoes_choice:listen")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as grant:
            result = await perform_world_action(99208, "echo_turnin")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "echoes_completed")
        self.assertEqual((result["xp"], result["credits"]), (140, 110))
        self.assertEqual(result["item"], "echo_fragment")
        self.assertEqual(grant.call_args.args[1], "abyss_echoes_chapter_1_done")
        self.assertEqual(grant.call_args.kwargs["item"], "echo_fragment")

    async def test_turnin_requires_choice_and_correct_location(self):
        progress = self._progress(1, -8, "winter_final_boss_done",
                                  "winter_campaign_done_14", "abyss_echoes_started")
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as grant:
            result = await perform_world_action(99209, "echo_turnin")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "echoes_evidence_missing")
        grant.assert_not_called()

    def test_rift_is_a_permanent_landmark(self):
        tile = generate_tile(2, -8)
        self.assertEqual(tile["key"], "echo_rift")
        self.assertEqual(tile["name"], "Разлом за пределами Бездны")

    def test_echo_start_button_requires_boss_and_campaign_flags(self):
        markup = tile_keyboard(1, -8, [
            "winter_final_boss_done", "winter_campaign_done_14"
        ])
        callbacks = [button.callback_data for row in markup.inline_keyboard for button in row]
        self.assertIn("world:echo_start", callbacks)


if __name__ == "__main__":
    unittest.main()
