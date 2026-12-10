import unittest

from skill_service import build_skill_tree


class SkillTreeTests(unittest.TestCase):
    def player(self, hero="cyborg", level=1):
        return {"hero": hero, "level": level}

    def test_each_class_has_distinct_core_and_two_specializations(self):
        trees = {
            hero: build_skill_tree(self.player(hero, 8), {"flags": []})
            for hero in ("cyborg", "ninja", "psionic")
        }
        core_ids = {
            hero: tuple(skill["id"] for skill in tree["skills"] if skill["branch"] == "core")
            for hero, tree in trees.items()
        }
        self.assertEqual(len(set(core_ids.values())), 3)
        for tree in trees.values():
            self.assertEqual(len(tree["specializations"]), 2)
            self.assertEqual(len(tree["skills"]), 7)

    def test_skill_points_unlock_every_two_levels(self):
        self.assertEqual(build_skill_tree(self.player(level=1), {"flags": []})["points_available"], 0)
        self.assertEqual(build_skill_tree(self.player(level=2), {"flags": []})["points_available"], 1)
        self.assertEqual(build_skill_tree(self.player(level=4), {"flags": []})["points_available"], 2)
        self.assertEqual(build_skill_tree(self.player(level=6), {"flags": []})["points_available"], 3)
        self.assertEqual(build_skill_tree(self.player(level=8), {"flags": []})["points_available"], 4)

    def test_core_skills_unlock_in_sequence(self):
        tree = build_skill_tree(self.player(level=6), {"flags": []})
        core = [skill for skill in tree["skills"] if skill["branch"] == "core"]
        self.assertTrue(core[0]["can_learn"])
        self.assertFalse(core[1]["can_learn"])
        self.assertFalse(core[2]["can_learn"])

    def test_learning_core_markers_unlocks_next_skill(self):
        tree = build_skill_tree(self.player(level=4), {"flags": ["skill:knight_guard"]})
        core = [skill for skill in tree["skills"] if skill["branch"] == "core"]
        self.assertEqual(tree["points_available"], 1)
        self.assertTrue(core[0]["learned"])
        self.assertTrue(core[1]["can_learn"])
        self.assertFalse(core[2]["can_learn"])

    def test_specialization_choices_appear_only_after_core_branch(self):
        flags = ["skill:knight_guard", "skill:knight_heart", "skill:knight_crush"]
        tree = build_skill_tree(self.player(level=8), {"flags": flags})
        options = [skill for skill in tree["skills"] if skill["level"] == 8]
        self.assertEqual(len(options), 2)
        self.assertTrue(all(skill["can_learn"] for skill in options))
        self.assertIsNone(tree["chosen_specialization"])

    def test_specialization_is_permanent_and_only_selected_branch_unlocks(self):
        flags = [
            "skill:knight_guard", "skill:knight_heart", "skill:knight_crush",
            "specialization:vanguard", "skill:knight_vanguard",
        ]
        tree = build_skill_tree(self.player(level=10), {"flags": flags})
        self.assertEqual(tree["chosen_specialization"], "vanguard")
        self.assertTrue(next(s for s in tree["skills"] if s["id"] == "knight_last_stand")["can_learn"])
        self.assertFalse(next(s for s in tree["skills"] if s["id"] == "knight_juggernaut")["can_learn"])
        self.assertFalse(next(s for s in tree["skills"] if s["id"] == "knight_annihilation")["can_learn"])
        self.assertEqual(tree["points_available"], 1)

    def test_each_class_has_two_distinct_specialization_paths(self):
        expected = {
            "cyborg": {"vanguard", "juggernaut"},
            "ninja": {"phantom", "executioner"},
            "psionic": {"arcanist", "warden"},
        }
        for hero, ids in expected.items():
            tree = build_skill_tree(self.player(hero, 8), {"flags": []})
            self.assertEqual({spec["id"] for spec in tree["specializations"]}, ids)

    def test_unknown_class_falls_back_to_knight_tree(self):
        tree = build_skill_tree(self.player(hero="legacy_unknown", level=2), {"flags": []})
        self.assertEqual(tree["class_name"], "Рыцарь")


if __name__ == "__main__":
    unittest.main()
