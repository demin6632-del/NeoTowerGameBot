import unittest

from world import (
    WORLD_LOCATIONS, ENCOUNTERS, world_map_keyboard, location_keyboard,
    world_text, choose_encounter, encounter_keyboard, encounter_reward,
    coordinate_event_keyboard, COORDINATE_EVENT_CHOICES,
    coordinate_trap, coordinate_trap_keyboard, coordinate_trap_disarm_success,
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
        self.assertIn("ШЕПЧУЩИЙ ЛЕС", text)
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


    def test_coordinate_random_event_keyboard_offers_multiple_real_choices(self):
        for event_index, options in COORDINATE_EVENT_CHOICES.items():
            keyboard = coordinate_event_keyboard(3, -2, event_index, "Старый вариант")
            found = callbacks(keyboard)
            self.assertEqual(len(found), len(options) + 1)
            for choice_id, _label, _xp, _credits in options:
                self.assertIn(f"world:resolve_at:3:-2:{event_index}:{choice_id}", found)
            self.assertIn("world:map", found)

    def test_coordinate_world_is_unbounded_and_deterministic(self):
        from world import generate_tile
        far_a = generate_tile(987654, -123456)
        far_b = generate_tile(987654, -123456)
        self.assertEqual(far_a, far_b)
        self.assertFalse(far_a["landmark"])
        self.assertTrue(far_a["name"])

    def test_five_original_landmarks_remain_at_starting_coordinates(self):
        from world import generate_tile
        self.assertEqual(generate_tile(0, 0)["name"], "Пепельная деревня")
        self.assertEqual(generate_tile(1, 0)["name"], "Шепчущий лес")
        self.assertEqual(generate_tile(0, 1)["name"], "Затонувший архив")
        self.assertEqual(generate_tile(-1, 0)["name"], "Чёрное болото")
        self.assertEqual(generate_tile(0, -1)["name"], "Кладбище безымянных")

    def test_position_is_saved_without_dropping_other_progress(self):
        from world import position_from_flags, set_position
        original = ["help", "quest_archive_started", "world_looted_sunken_archive"]
        updated = set_position(original, 1200, -450)
        self.assertEqual(position_from_flags(updated), (1200, -450))
        self.assertTrue(set(original).issubset(set(updated)))

    def test_map_exposes_four_unbounded_directions(self):
        from world import coordinate_map_keyboard
        found = callbacks(coordinate_map_keyboard(["world_pos_500_700"]))
        self.assertIn("world:move:500:699", found)
        self.assertIn("world:move:499:700", found)
        self.assertIn("world:move:501:700", found)
        self.assertIn("world:move:500:701", found)

    def test_search_rewards_are_stable_per_coordinate(self):
        from world import coordinate_search_reward
        reward = coordinate_search_reward(123, -456)
        self.assertEqual(reward, coordinate_search_reward(123, -456))
        self.assertIn(reward["material_quantity"], (1, 2, 3))

    def test_coordinate_traps_are_deterministic_and_have_bounded_rewards(self):
        found = next(
            (coordinate_trap(x, y) for x in range(-20, 21) for y in range(-20, 21)
             if coordinate_trap(x, y)),
            None,
        )
        self.assertIsNotNone(found)
        self.assertIn(found["threat"], (1, 2, 3))
        self.assertGreater(found["careful_chance"], found["swift_chance"])
        self.assertGreater(found["hp_damage"], 0)
        self.assertEqual(found["material_quantity"], {1: 1, 2: 1, 3: 2}[found["threat"]])

    def test_trap_disarm_roll_is_stable_and_rejects_unknown_approach(self):
        coords = next(
            (x, y) for x in range(-20, 21) for y in range(-20, 21)
            if coordinate_trap(x, y)
        )
        first = coordinate_trap_disarm_success(*coords, "careful")
        self.assertEqual(first, coordinate_trap_disarm_success(*coords, "careful"))
        self.assertFalse(coordinate_trap_disarm_success(*coords, "unknown"))

    def test_trap_keyboard_offers_two_disarm_approaches(self):
        coords = next(
            (x, y) for x in range(-20, 21) for y in range(-20, 21)
            if coordinate_trap(x, y)
        )
        trap = coordinate_trap(*coords)
        found = callbacks(coordinate_trap_keyboard(*coords, trap))
        self.assertIn(f"world:disarm_at:{coords[0]}:{coords[1]}:careful", found)
        self.assertIn(f"world:disarm_at:{coords[0]}:{coords[1]}:swift", found)

    def test_coordinate_event_completion_marker_is_stable_and_detectable(self):
        from world import coordinate_event_seen_flag, coordinate_event_was_seen
        marker = coordinate_event_seen_flag(12, -34, 2)
        self.assertEqual(marker, "world_event_seen_12_-34_2")
        self.assertFalse(coordinate_event_was_seen([], 12, -34, 2))
        self.assertTrue(coordinate_event_was_seen([marker], 12, -34, 2))


if __name__ == "__main__":
    unittest.main()
