import unittest

from world import WORLD_LOCATIONS, world_map_keyboard, location_keyboard, world_text


def callbacks(keyboard):
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    }


class FreeRoamTests(unittest.TestCase):
    def test_world_map_opens_every_region_without_story_flags(self):
        keyboard = world_map_keyboard([])
        found = callbacks(keyboard)
        self.assertEqual(len(found), len(WORLD_LOCATIONS))
        self.assertIn("world:loc:ashen_village", found)
        self.assertIn("world:loc:sunken_archive", found)

    def test_location_can_be_explored_without_story_progress(self):
        text = world_text("whispering_forest", [])
        self.assertIn("Шепчущий лес", text)
        self.assertIn("неизвестные тайны", text)
        self.assertIn("Осмотреть", " ".join(
            button.text for row in location_keyboard("whispering_forest", False).inline_keyboard
            for button in row
        ))

    def test_searched_location_shows_completed_state(self):
        flags = ["world_looted_black_marsh"]
        text = world_text("black_marsh", flags)
        self.assertIn("уже исследовал", text)
        labels = " ".join(
            button.text for row in location_keyboard("black_marsh", True).inline_keyboard
            for button in row
        )
        self.assertIn("Вернуться к карте", labels)

    def test_each_region_has_a_non_repeatable_reward(self):
        for location in WORLD_LOCATIONS.values():
            self.assertTrue(location["reward"])
            self.assertTrue(location["search_text"])
            self.assertTrue(location["searched_again"])


if __name__ == "__main__":
    unittest.main()
