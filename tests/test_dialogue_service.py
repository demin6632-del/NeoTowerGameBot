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


    def test_hidden_quest_is_revealed_at_the_royal_crypt(self):
        user_id = 12348
        set_story_progress(user_id, 0, ["world_pos_-4_0"])
        npc = dialogue_for_location(-4, 0)
        self.assertEqual(npc["id"], "crypt_scribe")
        result = choose_dialogue(user_id, "crypt_scribe", "inscription")
        self.assertTrue(result["ok"])
        self.assertIn("quest_silent_name_started", get_story_progress(user_id)["flags"])
        self.assertIsNone(dialogue_for_location(4, 0, []))

    def test_last_standard_requires_both_crypt_clue_and_fourth_watchfire_reveal(self):
        self.assertIsNone(dialogue_for_location(4, 0, []))
        self.assertIsNone(dialogue_for_location(4, 0, ["quest_silent_name_started"]))
        self.assertIsNone(dialogue_for_location(4, 0, ["story_last_bearer_revealed"]))
        self.assertEqual(
            dialogue_for_location(4, 0, [
                "quest_silent_name_started", "story_last_bearer_revealed"
            ])["id"],
            "last_standard",
        )

    def test_last_standard_cannot_be_triggered_before_fourth_watchfire_reveal(self):
        user_id = 12353
        set_story_progress(user_id, 0, [
            "world_pos_4_0", "quest_silent_name_started",
        ])
        result = choose_dialogue(user_id, "last_standard", "answer")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "dialogue_unavailable")

    def test_hidden_quest_completion_grants_reward_once(self):
        user_id = 12349
        set_story_progress(user_id, 0, [
            "world_pos_4_0", "quest_silent_name_started", "story_last_bearer_revealed",
        ])
        with patch("dialogue_service.grant_reward_once", return_value=True) as reward:
            result = choose_dialogue(user_id, "last_standard", "answer")
        self.assertTrue(result["ok"])
        self.assertEqual(result["xp"], 140)
        self.assertEqual(result["credits"], 110)
        reward.assert_called_once_with(
            user_id, "quest_silent_name_done", 140, 110,
            extra_flags=["dialogue:last_standard:answer", "story_standard_memory_fragment"],
        )


    def test_marta_is_available_in_the_village_alongside_her_quest(self):
        user_id = 12350
        set_story_progress(user_id, 0, ["world_pos_0_0"])
        npc = dialogue_for_location(0, 0, ["world_pos_0_0"])
        self.assertEqual(npc["id"], "marta")
        self.assertEqual(npc["relationship"]["label"], "Незнакомец")
        self.assertEqual({choice["id"] for choice in npc["choices"]}, {"village", "watchfire", "heir"})

    def test_first_time_conversations_raise_trust_and_unlock_memory(self):
        user_id = 12351
        set_story_progress(user_id, 0, ["world_pos_0_0"])
        first = choose_dialogue(user_id, "marta", "village")
        self.assertEqual(first["relationship"]["score"], 1)
        repeated = choose_dialogue(user_id, "marta", "village")
        self.assertTrue(repeated["repeat"])
        self.assertEqual(repeated["relationship"]["score"], 1)
        second = choose_dialogue(user_id, "marta", "watchfire")
        self.assertEqual(second["relationship"]["score"], 2)
        npc = dialogue_for_location(0, 0, get_story_progress(user_id)["flags"])
        self.assertIn("memory", {choice["id"] for choice in npc["choices"]})

    def test_memory_topic_is_gated_and_persisted(self):
        user_id = 12352
        set_story_progress(user_id, 0, ["world_pos_0_0"])
        denied = choose_dialogue(user_id, "marta", "memory")
        self.assertFalse(denied["ok"])
        self.assertEqual(denied["error"], "relationship_too_low")
        choose_dialogue(user_id, "marta", "village")
        choose_dialogue(user_id, "marta", "watchfire")
        unlocked = choose_dialogue(user_id, "marta", "memory")
        self.assertTrue(unlocked["ok"])
        self.assertIn("npc_memory:marta", get_story_progress(user_id)["flags"])


    def test_elian_echo_unlocks_after_fragment_and_persists_one_irreversible_choice(self):
        user_id = 12354
        set_story_progress(user_id, 0, ["world_pos_0_1"])
        self.assertIsNone(dialogue_for_location(0, 1, ["world_pos_0_1"]))

        set_story_progress(user_id, 0, [
            "world_pos_0_1", "story_standard_memory_fragment",
        ])
        npc = dialogue_for_location(0, 1, get_story_progress(user_id)["flags"])
        self.assertEqual(npc["id"], "elian_echo")
        self.assertEqual(
            {choice["id"] for choice in npc["choices"]},
            {"give_fragment", "keep_fragment", "break_fragment"},
        )

        chosen = choose_dialogue(user_id, "elian_echo", "keep_fragment")
        self.assertTrue(chosen["ok"])
        self.assertIn("Башни", chosen["message"])
        flags = get_story_progress(user_id)["flags"]
        self.assertIn("story_elian_choice:keep_fragment", flags)
        tower = dialogue_for_location(0, 1, flags)
        self.assertEqual(tower["id"], "tower_echo")
        self.assertEqual({choice["id"] for choice in tower["choices"]}, {"answer"})

        tower_response = choose_dialogue(user_id, "tower_echo", "answer")
        self.assertTrue(tower_response["ok"])
        self.assertIn("карту первого яруса", tower_response["message"])
        tower_flags = get_story_progress(user_id)["flags"]
        self.assertIn("story_tower_echo_answered", tower_flags)
        self.assertIn("story_memory_route:solo", tower_flags)
        self.assertIsNone(dialogue_for_location(0, 1, tower_flags))

        rejected = choose_dialogue(user_id, "elian_echo", "give_fragment")
        self.assertFalse(rejected["ok"])
        self.assertEqual(rejected["error"], "story_choice_already_made")
        self.assertNotIn("story_elian_choice:give_fragment", get_story_progress(user_id)["flags"])

        village_flags = [
            flag for flag in tower_flags if not flag.startswith("world_pos_")
        ] + ["world_pos_0_0"]
        set_story_progress(user_id, 0, village_flags)
        marta = dialogue_for_location(0, 0, village_flags)
        self.assertIn("aftermath", {choice["id"] for choice in marta["choices"]})
        aftermath = choose_dialogue(user_id, "marta", "aftermath")
        self.assertTrue(aftermath["ok"])
        self.assertIn("путь, которого нет на картах", aftermath["message"])
        self.assertNotIn(
            "aftermath",
            {choice["id"] for choice in dialogue_for_location(
                0, 0, get_story_progress(user_id)["flags"]
            )["choices"]},
        )



    def test_each_memory_choice_sets_a_distinct_open_world_route(self):
        expected = {
            "give_fragment": "story_memory_route:elian",
            "keep_fragment": "story_memory_route:solo",
            "break_fragment": "story_memory_route:hunted",
        }
        for index, (choice, route_flag) in enumerate(expected.items(), start=12355):
            with self.subTest(choice=choice):
                set_story_progress(index, 0, [
                    "world_pos_0_1", "story_standard_memory_fragment",
                ])
                selected = choose_dialogue(index, "elian_echo", choice)
                self.assertTrue(selected["ok"])
                tower = choose_dialogue(index, "tower_echo", "answer")
                self.assertTrue(tower["ok"])
                flags = get_story_progress(index)["flags"]
                self.assertIn(route_flag, flags)


    def test_archive_witness_unlocks_after_route_event_and_opens_followup(self):
        user_id = 12361
        flags = [
            "world_pos_0_1", "story_tower_echo_answered",
            "story_memory_route:solo", "story_route_event_done:solo",
        ]
        set_story_progress(user_id, 0, flags)
        npc = dialogue_for_location(0, 1, flags)
        self.assertEqual(npc["id"], "archive_witness")
        self.assertEqual({choice["id"] for choice in npc["choices"]}, {"record"})

        with patch("dialogue_service.grant_reward_once", return_value=True) as reward:
            result = choose_dialogue(user_id, "archive_witness", "record")
        self.assertTrue(result["ok"])
        self.assertIn("Под первой лестницей", result["message"])
        self.assertEqual((result["xp"], result["credits"]), (60, 50))
        self.assertEqual(reward.call_args.args[1], "story_route_witness_done")
        self.assertIn(
            "story_route_followup_unlocked:solo",
            reward.call_args.kwargs["extra_flags"],
        )

    def test_archive_witness_is_hidden_until_route_event_is_completed(self):
        flags = [
            "world_pos_0_1", "story_tower_echo_answered",
            "story_memory_route:elian",
        ]
        self.assertIsNone(dialogue_for_location(0, 1, flags))

if __name__ == "__main__":
    unittest.main()
