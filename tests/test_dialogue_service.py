import os
import tempfile
import unittest
from unittest.mock import patch

import database
from database import get_story_progress, init_db, set_story_progress
from dialogue_service import choose_dialogue, dialogue_for_location


class NpcDialogueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "dialogue.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
        for item in self.patches:
            item.start()
        init_db()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_new_regions_have_location_specific_npc_topics(self):
        north = dialogue_for_location(0, -4)
        harbor = dialogue_for_location(0, 4)
        self.assertEqual(north["id"], "watcher")
        self.assertEqual(harbor["id"], "captain")
        self.assertEqual(len(north["choices"]), 3)
        self.assertEqual(len(harbor["choices"]), 3)
        self.assertIsNone(dialogue_for_location(3, 3))

    def test_dialogue_is_saved_and_cannot_be_repeated_for_progress(self):
        user_id = 12345
        set_story_progress(user_id, 0, ["world_pos_0_-4"])
        first = choose_dialogue(user_id, "watcher", "signals")
        second = choose_dialogue(user_id, "watcher", "signals")
        self.assertTrue(first["ok"])
        self.assertFalse(first["repeat"])
        self.assertTrue(second["repeat"])
        flags = get_story_progress(user_id)["flags"]
        self.assertIn("dialogue:watcher:signals", flags)

    def test_npc_dialogue_requires_correct_world_location(self):
        user_id = 12346
        set_story_progress(user_id, 0, ["world_pos_0_0"])
        result = choose_dialogue(user_id, "captain", "fleet")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "npc_not_here")

    def test_invalid_topic_is_rejected(self):
        result = choose_dialogue(12347, "watcher", "invented_topic")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "dialogue_unavailable")


if __name__ == "__main__":
    unittest.main()
