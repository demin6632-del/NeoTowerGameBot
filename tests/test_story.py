import unittest

from story import story_keyboard, story_text


def callback_data(keyboard):
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    }


class StoryChapterTests(unittest.TestCase):
    def test_first_scene_offers_two_distinct_routes(self):
        keyboard = story_keyboard(0)
        self.assertEqual(callback_data(keyboard), {"story:forest", "story:road"})
        text = story_text(0, [])
        self.assertIn("Граница забытых земель", text)
        self.assertIn("две дороги", text)

    def test_second_scene_reacts_to_route_choice(self):
        forest = story_text(1, ["forest"])
        road = story_text(1, ["road"])
        self.assertIn("чёрные кроны", forest)
        self.assertIn("каменную дорогу", road)

    def test_help_choice_has_a_distinct_story_outcome(self):
        helped = story_text(2, ["help", "forest"])
        ignored = story_text(2, ["leave", "road"])
        self.assertIn("лечебное зелье", helped)
        self.assertIn("оставляешь путника позади", ignored)

    def test_final_scene_reflects_rune_choice_and_has_battle_action(self):
        touched = story_text(3, ["rune", "help"])
        bypassed = story_text(3, ["bypass", "leave"])
        self.assertIn("вспыхивает холодным светом", touched)
        self.assertIn("обходишь алтарь", bypassed)
        self.assertIn("story:battle", callback_data(story_keyboard(3)))


if __name__ == "__main__":
    unittest.main()
