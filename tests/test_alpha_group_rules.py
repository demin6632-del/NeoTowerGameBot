import unittest

from feedback_moderation import inspect_feedback_text


class AlphaGroupRulesTests(unittest.TestCase):
    def test_political_discussion_is_flagged(self):
        self.assertIn("Политические", inspect_feedback_text("Давайте обсудим политику"))

    def test_religious_discussion_is_flagged(self):
        self.assertIn("Религиозные", inspect_feedback_text("Спор о религии не относится к игре"))

    def test_game_discussion_is_allowed(self):
        self.assertIsNone(inspect_feedback_text("Как открыть следующий этаж и победить босса?"))

    def test_empty_text_is_allowed(self):
        self.assertIsNone(inspect_feedback_text("   "))

    def test_insult_is_flagged(self):
        self.assertIn("Оскорбления", inspect_feedback_text("Ты идиот"))


if __name__ == "__main__":
    unittest.main()
