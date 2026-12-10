import unittest

from world import (
    WORLD_LOCATIONS, ENCOUNTERS, world_map_keyboard, location_keyboard,
    world_text, choose_encounter, encounter_keyboard, encounter_reward,
)


def callbacks(keyboard):
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    }


class FreeRoamTests(unittest.TestCase):
    def test_world_map_opens_every_region_without_story_flags(self):
        found = callbacks(world_map_keyboard([]))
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

    def test_locations_offer_neighbor_travel_and_village_npc(self):
        village = callbacks(location_keyboard("ashen_village", False, []))
        forest = callbacks(location_keyboard("whispering_forest", False, []))
        self.assertIn("world:travel:whispering_forest", village)
        self.assertIn("world:npc:marta", village)
        self.assertIn("world:travel:black_marsh", forest)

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
            self.assertTrue(location["neighbors"])

    def test_each_region_has_persistent_encounters_with_choices(self):
        for location_id, encounters in ENCOUNTERS.items():
            self.assertEqual(set(encounters), set(ENCOUNTERS[location_id]))
            for encounter_id, encounter in encounters.items():
                self.assertTrue(encounter["text"])
                self.assertTrue(encounter["choices"])
                keyboard = encounter_keyboard(location_id, encounter_id)
                self.assertTrue(callbacks(keyboard))
                for choice in encounter["choices"]:
                    self.assertIsNotNone(encounter_reward(location_id, encounter_id, choice))
            self.assertIn(choose_encounter(location_id), encounters)

    def test_encounters_are_hidden_after_completion(self):
        flags = ["world_event_done_ashen_village_bell"]
        self.assertFalse(any(
            data.startswith("world:encounter:")
            for data in callbacks(location_keyboard("ashen_village", False, flags))
        ))


if __name__ == "__main__":
    unittest.main()
