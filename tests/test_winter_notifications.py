import unittest
from datetime import date

from winter_notifications import POLL_SECONDS, _events_for_date


class WinterNotificationScheduleTests(unittest.TestCase):
    def test_scheduler_poll_is_short_enough_for_midnight_notices(self):
        self.assertEqual(POLL_SECONDS, 10)

    def test_event_start_notice(self):
        events = _events_for_date(date(2026, 12, 30))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][0], "winter_start")
        self.assertIn("WINTER OF ABYSS", events[0][1])

    def test_each_campaign_day_has_one_chapter_notice(self):
        for day in range(1, 15):
            current = date(2027, 1, day)
            events = _events_for_date(current)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0][0], f"winter_chapter_{day:02d}")
            self.assertIn(f"ГЛАВА {day}/14", events[0][1])

    def test_final_boss_notice_is_included_with_last_chapter(self):
        events = _events_for_date(date(2027, 1, 14))
        self.assertIn("финальный босс", events[0][1])

    def test_grace_day_notice(self):
        events = _events_for_date(date(2027, 1, 15))
        self.assertEqual(events[0][0], "winter_grace_day")

    def test_event_end_notice(self):
        events = _events_for_date(date(2027, 1, 16))
        self.assertEqual(events[0][0], "winter_event_closed")

    def test_no_notice_on_unlisted_date(self):
        self.assertEqual(_events_for_date(date(2026, 12, 31)), [])
        self.assertEqual(_events_for_date(date(2027, 1, 17)), [])


if __name__ == "__main__":
    unittest.main()
