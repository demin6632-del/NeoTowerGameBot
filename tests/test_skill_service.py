import unittest

from skill_service import build_skill_tree


class SkillTreeTests(unittest.TestCase):
    def player(self, hero="cyborg", level=1):
        return {"hero": hero, "level": level}

    def test_each_class_has_distinct_three_skill_branch(self):
        names = {
            hero: [skill["id"] for skill in build_skill_tree(self.player(hero, 6), {"flags": []})["skills"]]
            for hero in ("cyborg", "ninja", "psionic")
        }
        self.assertEqual(len(set(tuple(value) for value in names.values())), 3)
        self.assertEqual(len(names["cyborg"]), 3)

    def test_skill_points_unlock_every_two_levels(self):
        self.assertEqual(build_skill_tree(self.player(level=1), {"flags": []})["points_available"], 0)
        self.assertEqual(build_skill_tree(self.player(level=2), {"flags": []})["points_available"], 1)
        self.assertEqual(build_skill_tree(self.player(level=4), {"flags": []})["points_available"], 2)
        self.assertEqual(build_skill_tree(self.player(level=6), {"flags": []})["points_available"], 3)

    def test_skills_unlock_in_sequence(self):
        tree = build_skill_tree(self.player(level=6), {"flags": []})
        self.assertTrue(tree["skills"][0]["can_learn"])
        self.assertFalse(tree["skills"][1]["can_learn"])
        self.assertFalse(tree["skills"][2]["can_learn"])

    def test_learning_marker_unlocks_next_skill_and_spends_point(self):
        tree = build_skill_tree(self.player(level=4), {"flags": ["skill:knight_guard"]})
        self.assertEqual(tree["points_available"], 1)
        self.assertTrue(tree["skills"][0]["learned"])
        self.assertTrue(tree["skills"][1]["can_learn"])
        self.assertFalse(tree["skills"][2]["can_learn"])

    def test_unknown_class_falls_back_to_knight_tree(self):
        tree = build_skill_tree(self.player(hero="legacy_unknown", level=2), {"flags": []})
        self.assertEqual(tree["class_name"], "Рыцарь")


if __name__ == "__main__":
    unittest.main()
