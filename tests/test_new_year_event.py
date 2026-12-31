import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from new_year_event import new_year_event_active, new_year_notice_for_time

HELSINKI = ZoneInfo("Europe/Helsinki")


class NewYearEventWindowTests(unittest.TestCase):
    def test_event_opens_at_midnight_helsinki(self):
        self.assertTrue(new_year_event_active(datetime(2027, 1, 1, 0, 0, tzinfo=HELSINKI)))

    def test_event_is_open_until_half_past_midnight(self):
        self.assertTrue(new_year_event_active(datetime(2027, 1, 1, 0, 29, 59, tzinfo=HELSINKI)))
        self.assertFalse(new_year_event_active(datetime(2027, 1, 1, 0, 30, tzinfo=HELSINKI)))

    def test_event_is_closed_before_new_year(self):
        self.assertFalse(new_year_event_active(datetime(2026, 12, 31, 23, 59, tzinfo=HELSINKI)))

    def test_event_window_uses_moscow_local_midnight(self):
        moscow = ZoneInfo("Europe/Moscow")
        self.assertTrue(new_year_event_active(datetime(2027, 1, 1, 0, 0, tzinfo=moscow)))
        self.assertTrue(new_year_event_active(datetime(2027, 1, 1, 0, 29, tzinfo=moscow)))
        self.assertFalse(new_year_event_active(datetime(2027, 1, 1, 0, 30, tzinfo=moscow)))

    def test_event_does_not_repeat_in_future_years(self):
        self.assertFalse(new_year_event_active(datetime(2028, 1, 1, 0, 0, tzinfo=HELSINKI)))

    def test_countdown_notice_starts_at_2350(self):
        notice = new_year_notice_for_time(datetime(2026, 12, 31, 23, 50, tzinfo=HELSINKI))
        self.assertEqual(notice[0], "new_year_countdown")

    def test_midnight_notice_is_sent_at_local_midnight(self):
        notice = new_year_notice_for_time(datetime(2027, 1, 1, 0, 0, tzinfo=HELSINKI))
        self.assertEqual(notice[0], "new_year_midnight")

    def test_midnight_notice_catches_up_after_scheduler_delay(self):
        notice = new_year_notice_for_time(datetime(2027, 1, 1, 0, 8, tzinfo=HELSINKI))
        self.assertEqual(notice[0], "new_year_midnight")

    def test_midnight_notice_window_ends_before_last_call(self):
        notice = new_year_notice_for_time(datetime(2027, 1, 1, 0, 19, 59, tzinfo=HELSINKI))
        self.assertEqual(notice[0], "new_year_midnight")
        last_call = new_year_notice_for_time(datetime(2027, 1, 1, 0, 20, tzinfo=HELSINKI))
        self.assertEqual(last_call[0], "new_year_last_call")

    def test_last_call_catches_up_after_scheduler_delay(self):
        notice = new_year_notice_for_time(datetime(2027, 1, 1, 0, 25, tzinfo=HELSINKI))
        self.assertEqual(notice[0], "new_year_last_call")

    def test_no_notice_after_altar_closes(self):
        self.assertIsNone(new_year_notice_for_time(datetime(2027, 1, 1, 0, 30, tzinfo=HELSINKI)))

    def test_final_reminder_is_sent_at_0020(self):
        notice = new_year_notice_for_time(datetime(2027, 1, 1, 0, 20, tzinfo=HELSINKI))
        self.assertEqual(notice[0], "new_year_last_call")


if __name__ == "__main__":
    unittest.main()
