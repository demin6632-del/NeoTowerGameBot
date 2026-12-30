import unittest
from datetime import date
from unittest.mock import patch

from winter_campaign import (
    WINTER_CHAPTERS,
    campaign_day,
    campaign_progress,
    next_campaign_chapter,
)
from world_service import perform_world_action


class WinterCampaignScheduleTests(unittest.TestCase):
    def test_campaign_has_fourteen_chapters(self):
        self.assertEqual(len(WINTER_CHAPTERS), 14)
        self.assertEqual([chapter["day"] for chapter in WINTER_CHAPTERS], list(range(1, 15)))

    def test_chapters_unlock_one_per_day(self):
        self.assertEqual(campaign_day(date(2026, 12, 31)), 0)
        self.assertEqual(campaign_day(date(2027, 1, 1)), 1)
        self.assertEqual(campaign_day(date(2027, 1, 7)), 7)
        self.assertEqual(campaign_day(date(2027, 1, 14)), 14)
        self.assertEqual(campaign_day(date(2027, 1, 15)), 14)

    def test_missed_chapters_remain_available_in_order(self):
        first = next_campaign_chapter([], date(2027, 1, 5))
        self.assertEqual(first["day"], 1)
        flags = [f"winter_campaign_done_{day}" for day in range(1, 4)]
        self.assertEqual(next_campaign_chapter(flags, date(2027, 1, 5))["day"], 4)

    def test_future_chapters_do_not_unlock_early(self):
        self.assertIsNone(next_campaign_chapter([], date(2026, 12, 30)))
        flags = [f"winter_campaign_done_{day}" for day in range(1, 5)]
        self.assertIsNone(next_campaign_chapter(flags, date(2027, 1, 4)))

    def test_campaign_progress_reports_coordinate_discovery(self):
        state = campaign_progress([], date(2027, 1, 1))
        self.assertEqual((state["completed"], state["unlocked"], state["total"]), (0, 1, 14))
        self.assertFalse(state["next"]["location_found"])
        flags = ["world_found_0_-5"]
        self.assertTrue(campaign_progress(flags, date(2027, 1, 1))["next"]["location_found"])


class WinterCampaignActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_chapter_claim_requires_discovery_and_grants_reward_once(self):
        chapter = WINTER_CHAPTERS[0]
        flags = ["world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
                 "winter_campaign_started_1", "world_found_0_-5"]
        progress = {"scene": 0, "flags": flags, "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.next_campaign_chapter", return_value=chapter), patch(
            "world_service.grant_reward_once", return_value=True
        ) as grant:
            result = await perform_world_action(99001, "winter_chapter")
        self.assertTrue(result["ok"])
        self.assertEqual(result["chapter"], 1)
        self.assertEqual((result["xp"], result["credits"], result["shards"]), (30, 20, 1))
        self.assertEqual(grant.call_args.args[1], "winter_campaign_done_1")
        self.assertEqual(grant.call_args.kwargs["item"], "snowflake_shard")

    async def test_chapter_claim_rejects_missing_coordinate(self):
        chapter = WINTER_CHAPTERS[0]
        flags = ["world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
                 "winter_campaign_started_1"]
        progress = {"scene": 0, "flags": flags, "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.next_campaign_chapter", return_value=chapter), patch(
            "world_service.grant_reward_once"
        ) as grant:
            result = await perform_world_action(99002, "winter_chapter")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_chapter_location_missing")
        grant.assert_not_called()

    async def test_chapter_claim_requires_completed_prologue_quest(self):
        progress = {"scene": 0, "flags": ["world_pos_0_-2", "winter_sanctuary_done"], "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ):
            result = await perform_world_action(99003, "winter_chapter")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_campaign_locked")


    async def test_new_campaign_chapter_cannot_be_started_on_completion_grace_day(self):
        progress = {"scene": 0, "flags": [
            "world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
        ], "completed": False}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(99004, "winter_chapter_start")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_event_inactive")

    async def test_unstarted_chapter_cannot_be_claimed_on_grace_day(self):
        progress = {"scene": 0, "flags": [
            "world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
            "world_found_0_-5",
        ], "completed": False}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.next_campaign_chapter", return_value=WINTER_CHAPTERS[0]
        ), patch("world_service.grant_reward_once") as grant:
            result = await perform_world_action(99008, "winter_chapter")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_chapter_not_started")
        grant.assert_not_called()


if __name__ == "__main__":
    unittest.main()
