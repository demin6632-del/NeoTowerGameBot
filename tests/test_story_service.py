import unittest
from unittest.mock import patch

from story_service import choose_story


PLAYER = {"id": 42, "name": "Carodey"}


class StoryServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_route_choice_advances_existing_scene(self):
        with patch("story_service.get_player", return_value=PLAYER), patch(
            "story_service.get_story_progress",
            return_value={"scene": 0, "flags": [], "completed": False},
        ), patch("story_service.set_story_progress") as save:
            result = await choose_story(42, "forest")

        self.assertTrue(result["ok"])
        self.assertEqual(result["scene"], 1)
        self.assertIn("forest", result["flags"])
        save.assert_called_once_with(42, 1, ["forest"], False)

    async def test_help_reward_uses_existing_idempotent_reward_operation(self):
        with patch("story_service.get_player", return_value=PLAYER), patch(
            "story_service.get_story_progress",
            side_effect=[
                {"scene": 1, "flags": ["road"], "completed": False},
                {"scene": 1, "flags": ["road", "help_rewarded"], "completed": False},
            ],
        ), patch("story_service.grant_reward_once", return_value=True) as reward, patch(
            "story_service.set_story_progress"
        ) as save:
            result = await choose_story(42, "help")

        reward.assert_called_once_with(42, "help_rewarded", item="health_potion")
        self.assertIn("help_rewarded", result["flags"])
        self.assertEqual(result["scene"], 2)
        save.assert_called_once()

    async def test_chapter_reward_is_not_repeated_after_replay(self):
        with patch("story_service.get_player", return_value=PLAYER), patch(
            "story_service.get_story_progress",
            return_value={"scene": 2, "flags": ["help", "help_rewarded"], "completed": False},
        ), patch("story_service.grant_reward_once", return_value=True) as reward, patch(
            "story_service.set_story_progress"
        ):
            first = await choose_story(42, "rune")

        self.assertEqual(first["scene"], 3)
        reward.assert_called_once_with(42, "chapter_rewarded", 50, 0)

        with patch("story_service.get_player", return_value=PLAYER), patch(
            "story_service.get_story_progress",
            return_value={"scene": 2, "flags": ["chapter_rewarded"], "completed": False},
        ), patch("story_service.grant_reward_once") as reward_again, patch(
            "story_service.set_story_progress"
        ):
            replay = await choose_story(42, "bypass")

        reward_again.assert_not_called()
        self.assertIn("chapter_rewarded", replay["flags"])
        self.assertIn("bypass", replay["flags"])

    async def test_restart_preserves_reward_and_world_quest_markers(self):
        flags = ["forest", "chapter_rewarded", "world_pos_4_9", "quest_archive_started", "help",
                 "npc_relation:marta:2", "npc_memory:marta", "dialogue:marta:village"]
        with patch("story_service.get_player", return_value=PLAYER), patch(
            "story_service.get_story_progress",
            return_value={"scene": 3, "flags": flags, "completed": True},
        ), patch("story_service.set_story_progress") as save:
            result = await choose_story(42, "restart")

        self.assertEqual(result["scene"], 0)
        self.assertEqual(
            set(result["flags"]),
            {"chapter_rewarded", "world_pos_4_9", "quest_archive_started",
             "npc_relation:marta:2", "npc_memory:marta", "dialogue:marta:village"},
        )
        save.assert_called_once()

    async def test_stale_or_invalid_choice_does_not_change_progress(self):
        with patch("story_service.get_player", return_value=PLAYER), patch(
            "story_service.get_story_progress",
            return_value={"scene": 2, "flags": [], "completed": False},
        ), patch("story_service.set_story_progress") as save:
            stale = await choose_story(42, "forest")
            invalid = await choose_story(42, "give_me_credits")

        self.assertEqual(stale["error"], "choice_unavailable")
        self.assertEqual(invalid["error"], "invalid_choice")
        save.assert_not_called()

    async def test_battle_choice_marks_chapter_complete_without_resetting_flags(self):
        with patch("story_service.get_player", return_value=PLAYER), patch(
            "story_service.get_story_progress",
            return_value={"scene": 3, "flags": ["rune", "chapter_rewarded"], "completed": True},
        ), patch("story_service.set_story_progress") as save:
            result = await choose_story(42, "battle")

        self.assertTrue(result["battle"])
        self.assertTrue(result["completed"])
        self.assertEqual(result["flags"], ["rune", "chapter_rewarded"])
        save.assert_called_once_with(42, 3, ["rune", "chapter_rewarded"], True)


if __name__ == "__main__":
    unittest.main()
