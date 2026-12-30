import unittest
from datetime import date

from winter_campaign import (
    WINTER_CAMPAIGN,
    winter_campaign_unlocked_day,
    winter_campaign_next_stage,
    winter_campaign_state,
)


class WinterCampaignTests(unittest.TestCase):
    def test_campaign_has_fourteen_distinct_chapters(self):
        self.assertEqual(len(WINTER_CAMPAIGN), 14)
        self.assertEqual(len({stage["title"] for stage in WINTER_CAMPAIGN}), 14)
        for stage in WINTER_CAMPAIGN:
            self.assertEqual(len(stage["choices"]), 2)
            self.assertTrue(stage["intro"])
            self.assertTrue(stage["prompt"])

    def test_one_chapter_unlocks_per_day_from_january_first(self):
        self.assertEqual(winter_campaign_unlocked_day(date(2026, 12, 31)), 0)
        self.assertEqual(winter_campaign_unlocked_day(date(2027, 1, 1)), 1)
        self.assertEqual(winter_campaign_unlocked_day(date(2027, 1, 7)), 7)
        self.assertEqual(winter_campaign_unlocked_day(date(2027, 1, 14)), 14)
        self.assertEqual(winter_campaign_unlocked_day(date(2027, 1, 15)), 14)

    def test_incomplete_chapters_can_be_completed_as_backlog(self):
        flags = ["winter_daily_done_01", "winter_daily_done_02"]
        next_stage = winter_campaign_next_stage(flags, date(2027, 1, 5))
        self.assertEqual(next_stage[0], 3)
        self.assertEqual(winter_campaign_state(flags, date(2027, 1, 5))["completed_count"], 2)

    def test_completed_campaign_has_no_next_chapter(self):
        flags = [f"winter_daily_done_{index:02d}" for index in range(1, 15)]
        self.assertIsNone(winter_campaign_next_stage(flags, date(2027, 1, 14)))
        self.assertIsNone(winter_campaign_state(flags, date(2027, 1, 14))["next"])


if __name__ == "__main__":
    unittest.main()
