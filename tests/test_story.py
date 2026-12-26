import unittest

from story import story_keyboard, story_text


def callback_data(keyboard):
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    }


class StoryChapterTests(unittest.TestCase):
    def test_first_scene_establishes_the_fall_of_eidras(self):
        keyboard = story_keyboard(0)
        self.assertEqual(callback_data(keyboard), {"story:forest", "story:road"})
        text = story_text(0, [])
        self.assertIn("Эйдрас", text)
        self.assertIn("Чёрные врата", text)
        self.assertIn("Пепельный век", text)
        self.assertIn("шрам", text)

    def test_second_scene_reacts_to_route_choice(self):
        forest = story_text(1, ["forest"])
        road = story_text(1, ["road"])
        self.assertIn("колокольчики без язычков", forest)
        self.assertIn("пустых сапог", road)
        self.assertIn("королевских хранителей", forest)
        self.assertIn("королевских хранителей", road)

    def test_help_choice_changes_the_encounter(self):
        helped = story_text(2, ["help", "forest"])
        ignored = story_text(2, ["leave", "road"])
        self.assertIn("Элиан рассказывает", helped)
        self.assertIn("лечебное зелье", helped)
        self.assertIn("медальон хранителя", ignored)

    def test_rune_choice_changes_the_revelation(self):
        touched = story_text(3, ["rune", "help"])
        bypassed = story_text(3, ["bypass", "leave"])
        self.assertIn("тронном зале Эйдраса", touched)
        self.assertIn("чёрная искра", touched)
        self.assertIn("обходишь алтарь", bypassed)
        self.assertIn("Башню Пепла", touched)
        self.assertIn("Башню Пепла", bypassed)

    def test_post_battle_story_has_real_investigation_branches(self):
        self.assertEqual(callback_data(story_keyboard(4)), {"story:aftermath"})
        self.assertEqual(callback_data(story_keyboard(5)), {"story:archive", "story:tracks"})
        archive = story_text(5, ["archive"])
        tracks = story_text(5, ["tracks"])
        self.assertIn("журнал караула", archive)
        self.assertIn("человек с твоим лицом", tracks)
        self.assertNotEqual(archive, tracks)
        self.assertIn("затонувшем архиве", story_text(6, ["archive"]))
        self.assertIn("затонувшем архиве", story_text(6, ["tracks"]))

    def test_existing_final_scene_callbacks_are_preserved(self):
        self.assertEqual(
            callback_data(story_keyboard(3)),
            {"story:battle", "story:restart"},
        )


if __name__ == "__main__":
    unittest.main()
