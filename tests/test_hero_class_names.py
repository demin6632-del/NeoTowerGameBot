import unittest

from heroes import HEROES
from keyboards import heroes_keyboard


class HeroClassNamingTests(unittest.TestCase):
    def test_classes_have_standard_display_names(self):
        self.assertEqual(HEROES["cyborg"]["name"], "🛡️ Рыцарь")
        self.assertEqual(HEROES["ninja"]["name"], "🗡️ Ассасин")
        self.assertEqual(HEROES["psionic"]["name"], "🔮 Маг")

    def test_class_selection_keeps_existing_character_ids(self):
        buttons = heroes_keyboard().inline_keyboard
        self.assertEqual(
            [row[0].callback_data for row in buttons],
            ["hero_cyborg", "hero_ninja", "hero_psionic"],
        )


if __name__ == "__main__":
    unittest.main()
