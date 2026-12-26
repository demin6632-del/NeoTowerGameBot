import unittest

from world import LANDMARKS, generate_tile, region_for_coordinates


class OpenWorldRegionTests(unittest.TestCase):
    def test_region_selection_is_stable_and_covers_open_coordinates(self):
        self.assertEqual(region_for_coordinates(0, 0)["id"], "ashen_reach")
        self.assertEqual(region_for_coordinates(-5, 2)["id"], "forgotten_mires")
        self.assertEqual(region_for_coordinates(5, 2)["id"], "sunfractured_frontier")
        self.assertEqual(region_for_coordinates(1, -5)["id"], "northern_wastes")
        self.assertEqual(region_for_coordinates(1, 5)["id"], "drowned_coast")
        self.assertEqual(region_for_coordinates(100, 100)["id"], "sunfractured_frontier")

    def test_new_region_landmarks_are_registered(self):
        expected = {
            (-4, 0): "Склеп королей",
            (4, 0): "Крепость расколотого солнца",
            (0, -4): "Северный дозорный перевал",
            (0, 4): "Затонувшая гавань",
        }
        for coordinates, name in expected.items():
            tile = generate_tile(*coordinates)
            self.assertTrue(tile["landmark"])
            self.assertEqual(tile["name"], name)
            self.assertIn("Регион:", tile["description"])

    def test_every_tile_exposes_region_and_threat_metadata(self):
        for coordinates in ((0, 0), (2, 0), (-4, 0), (4, 0), (0, -4), (0, 4), (12, -9)):
            tile = generate_tile(*coordinates)
            self.assertIn(tile["region"]["id"], {
                "ashen_reach", "forgotten_mires", "sunfractured_frontier",
                "northern_wastes", "drowned_coast",
            })
            self.assertGreaterEqual(tile["threat"], 1)
            self.assertLessEqual(tile["threat"], 3)
            self.assertTrue(tile["threat_label"])

    def test_region_unlocks_are_tied_to_existing_quest_progress(self):
        from world import region_catalog, region_is_unlocked
        self.assertTrue(region_is_unlocked("ashen_reach", []))
        self.assertFalse(region_is_unlocked("forgotten_mires", []))
        self.assertTrue(region_is_unlocked("forgotten_mires", ["quest_mire_done"]))
        self.assertTrue(region_is_unlocked("sunfractured_frontier", ["quest_observatory_done"]))
        self.assertTrue(region_is_unlocked("northern_wastes", ["quest_keeper_done"]))
        self.assertTrue(region_is_unlocked("drowned_coast", ["quest_archive_done"]))
        catalog = region_catalog(["quest_mire_done"], 0, 0)
        mire = next(region for region in catalog if region["id"] == "forgotten_mires")
        self.assertTrue(mire["unlocked"])
        self.assertFalse(mire["discovered"])
        self.assertEqual(mire["recommended_level"], 3)

    def test_legacy_player_inside_region_keeps_access(self):
        from world import region_is_unlocked
        self.assertTrue(region_is_unlocked("sunfractured_frontier", [], current_region="sunfractured_frontier"))

    def test_each_outer_region_has_its_own_regional_encounter(self):
        from world import REGIONAL_EVENT_IDS, regional_event_candidates
        expected = {
            "forgotten_mires": 9,
            "sunfractured_frontier": 10,
            "northern_wastes": 11,
            "drowned_coast": 12,
        }
        self.assertEqual(REGIONAL_EVENT_IDS, expected)
        for region_id, event_id in expected.items():
            self.assertIn(event_id, regional_event_candidates(region_id, hazardous=False))
            self.assertIn(event_id, regional_event_candidates(region_id, hazardous=True))

    def test_regional_loot_quality_and_rewards_scale_with_threat(self):
        from world import coordinate_search_reward, regional_loot_tier
        self.assertEqual(regional_loot_tier(0, 0)["id"], "common")
        self.assertEqual(regional_loot_tier(-4, 0)["id"], "uncommon")
        self.assertEqual(regional_loot_tier(4, 0)["id"], "rare")
        common = coordinate_search_reward(0, 0)
        rare = coordinate_search_reward(4, 0)
        self.assertGreater(rare["xp"], common["xp"])
        self.assertGreater(rare["credits"], common["credits"])
        self.assertEqual(rare["loot_tier_label"], "Редкая")

    def test_each_region_generates_distinct_local_biomes(self):
        from world import REGIONAL_BIOMES, REGIONAL_FEATURES
        samples = {
            "ashen_reach": (2, 1),
            "forgotten_mires": (-5, 1),
            "sunfractured_frontier": (5, 1),
            "northern_wastes": (1, -5),
            "drowned_coast": (1, 5),
        }
        for region_id, coordinates in samples.items():
            tile = generate_tile(*coordinates)
            self.assertEqual(tile["region"]["id"], region_id)
            self.assertIn(tile["name"], [biome[1] for biome in REGIONAL_BIOMES[region_id]])
            self.assertTrue(any(feature in tile["description"] for feature in REGIONAL_FEATURES[region_id]))

    def test_each_outer_region_has_a_roaming_enemy_and_boss(self):
        from world import REGIONAL_BOSS_ENCOUNTERS, REGIONAL_ROAMING_ENCOUNTERS, REGIONAL_ROAMING_EVENT_IDS, regional_event_candidates
        expected = {
            "forgotten_mires": (13, "Корневой падальщик", 9, "Болотный пожиратель"),
            "sunfractured_frontier": (14, "Пепельный легионер", 10, "Солнечный автоматон"),
            "northern_wastes": (15, "Инеевый волк", 11, "Рыцарь инея"),
            "drowned_coast": (16, "Утопленник-гарпунщик", 12, "Капитан утонувших"),
        }
        for region_id, (roaming_id, roaming_name, boss_id, boss_name) in expected.items():
            candidates = regional_event_candidates(region_id, hazardous=True)
            self.assertIn(roaming_id, candidates)
            self.assertEqual(REGIONAL_ROAMING_ENCOUNTERS[roaming_id]["name"], roaming_name)
            self.assertEqual(REGIONAL_BOSS_ENCOUNTERS[boss_id]["name"], boss_name)
            self.assertEqual(REGIONAL_ROAMING_ENCOUNTERS[roaming_id]["region_id"], region_id)

    def test_existing_landmarks_keep_their_coordinates_and_names(self):
        self.assertEqual(generate_tile(0, 0)["name"], "Пепельная деревня")
        self.assertEqual(generate_tile(2, 0)["name"], "Старая обсерватория")
        self.assertIn((0, 0), LANDMARKS)
        self.assertIn((2, 0), LANDMARKS)


if __name__ == "__main__":
    unittest.main()
