import unittest
from datetime import date

from winter_event import winter_event_active


class WinterEventTests(unittest.TestCase):
    def test_event_starts_on_december_30(self):
        self.assertTrue(winter_event_active(date(2026, 12, 30)))

    def test_event_is_active_on_january_14(self):
        self.assertTrue(winter_event_active(date(2027, 1, 14)))

    def test_event_is_inactive_before_start(self):
        self.assertFalse(winter_event_active(date(2026, 12, 29)))

    def test_event_is_inactive_after_end(self):
        self.assertFalse(winter_event_active(date(2027, 1, 15)))


if __name__ == "__main__":
    unittest.main()
