import unittest

from keyboards import battle_keyboard, main_keyboard


class TelegramVisualRefreshTests(unittest.TestCase):
    def test_main_menu_uses_compact_thematic_labels(self):
        keyboard = main_keyboard()
        labels = [
            button.text
            for row in keyboard.keyboard
            for button in row
        ]
        self.assertEqual(len(keyboard.keyboard), 4)
        self.assertEqual(
            labels,
            [
                "🧭 Мир", "📖 Сюжет",
                "⚔️ Бой", "🎒 Рюкзак",
                "🧙 Герой", "🛒 Лавка",
                "📜 Задания", "🏰 Башня",
            ],
        )
        self.assertIn("Бездна", keyboard.input_field_placeholder)

    def test_battle_menu_keeps_all_five_actions(self):
        keyboard = battle_keyboard()
        labels = [
            button.text
            for row in keyboard.keyboard
            for button in row
        ]
        self.assertEqual(
            labels,
            ["⚔️ Атаковать", "✨ Навык", "🛡 Защита", "💊 Зелье", "🏃 Отступить"],
        )
        self.assertIn("тактику", keyboard.input_field_placeholder)


if __name__ == "__main__":
    unittest.main()
