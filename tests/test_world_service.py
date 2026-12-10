import unittest
from unittest.mock import patch

from world_service import perform_world_action


PLAYER_PROGRESS = {"scene": 0, "flags": [], "completed": False}


class WorldServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_coordinate_search_uses_stable_reward_marker(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            result = await perform_world_action(42, "search")
        self.assertEqual(result["status"], "searched")
        self.assertGreater(result["xp"], 0)
        self.assertEqual(reward.call_args.args[1], "world_found_0_0")

    async def test_search_does_not_repeat_existing_reward(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_found_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "search")
        self.assertEqual(result["status"], "already_searched")
        reward.assert_not_called()

    async def test_event_requires_pending_state_before_reward(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "resolve_event")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "event_unavailable")
        reward.assert_not_called()

    async def test_event_can_be_started_and_resolved(self):
        event = __import__("world").coordinate_event(0, 0)
        event_index = __import__("world").COORDINATE_EVENTS.index(event)
        pending = f"world_pending_0_0_{event_index}"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            result = await perform_world_action(42, "resolve_event")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual(reward.call_args.args[1], f"world_event_seen_0_0_{event_index}")

    async def test_marta_starts_and_completes_existing_archive_quest(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.set_story_progress"
        ) as save:
            started = await perform_world_action(42, "marta")
        self.assertEqual(started["status"], "quest_started")
        save.assert_called_once()
        progress = {**PLAYER_PROGRESS, "flags": ["quest_archive_started", "world_looted_sunken_archive"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "marta")
        self.assertEqual(completed["status"], "quest_completed")
        reward.assert_called_once_with(42, "quest_archive_done", 70, 60)

    async def test_marta_is_only_available_at_starting_village(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_2_1"]}
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(42, "marta")
        self.assertEqual(result["error"], "marta_not_here")


if __name__ == "__main__":
    unittest.main()
