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


from telegram_visuals import (
    format_battle_status,
    format_battle_victory,
    format_battle_defeat,
    format_quest_log,
    format_daily_reward,
)


class TelegramMessageLayoutTests(unittest.TestCase):
    def test_battle_status_shows_hp_bars_and_boss(self):
        text = format_battle_status(
            {"name": "Путник", "hp": 100},
            {
                "player_hp": 75,
                "enemy_hp": 40,
                "enemy": {"name": "Страж", "hp": 80, "boss": True, "special": "Удар тьмы"},
                "skill_cooldown": 2,
            },
            4,
        )
        self.assertIn("75/100 HP", text)
        self.assertIn("40/80 HP", text)
        self.assertIn("💀 БОСС", text)
        self.assertIn("перезарядка 2", text)

    def test_world_victory_does_not_require_tower_floor(self):
        text = format_battle_victory({
            "awarded": True,
            "world_encounter": True,
            "enemy_name": "Теневой охотник",
            "reward": 18,
            "xp_reward": 26,
            "material": "abyss_crystal",
        }, 10)
        self.assertIn("Региональное столкновение", text)
        self.assertIn("+18 кредитов", text)
        self.assertIn("Кристалл Бездны", text)
        self.assertNotIn("Этаж Башни", text)

    def test_tower_victory_and_defeat(self):
        victory = format_battle_victory({
            "awarded": True, "floor": 10, "enemy_name": "Владыка",
            "reward": 500, "xp_reward": 350,
        }, 10)
        defeat = format_battle_defeat({"respawn_hp": 30})
        self.assertIn("Все испытания пройдены", victory)
        self.assertIn("30 HP", defeat)

    def test_quest_log_has_compact_progress(self):
        text = format_quest_log({
            "completed_count": 1, "total_count": 2, "active_count": 1,
            "quests": [
                {"title": "Старый архив", "status": "completed"},
                {"title": "След дозора", "status": "active", "objective": "Найти метку",
                 "progress": {"current": 1, "total": 2}},
            ],
        })
        self.assertIn("1/2", text)
        self.assertIn("Найти метку", text)
        self.assertIn("Прогресс: 1/2", text)

    def test_daily_reward_is_presented_as_a_reward_card(self):
        text = format_daily_reward(50, 250)
        self.assertIn("+50 опыта", text)
        self.assertIn("+250 кредитов", text)


if __name__ == "__main__":
    unittest.main()
