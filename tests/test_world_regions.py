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

    def test_existing_landmarks_keep_their_coordinates_and_names(self):
        self.assertEqual(generate_tile(0, 0)["name"], "Пепельная деревня")
        self.assertEqual(generate_tile(2, 0)["name"], "Старая обсерватория")
        self.assertIn((0, 0), LANDMARKS)
        self.assertIn((2, 0), LANDMARKS)


if __name__ == "__main__":
    unittest.main()
