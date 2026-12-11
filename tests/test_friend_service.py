import os
import tempfile
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db
from friend_service import friend_action, friends_overview


class PlayerFriendsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(database, "DATABASE", os.path.join(self.temp.name, "friends.db")), patch.object(database, "DATABASE_URL", None)]
        for item in self.patches: item.start()
        init_db()
        create_player(401, "Carodey", "cyborg", 120, 20, 8)
        create_player(402, "AshWalker", "ninja", 100, 25, 5)
        create_player(403, "VoidMage", "psionic", 90, 30, 4)

    def tearDown(self):
        for item in reversed(self.patches): item.stop()
        self.temp.cleanup()

    def test_search_finds_players_without_exposing_other_data(self):
        result = friend_action(401, "search", query="Ash")
        self.assertTrue(result["ok"])
        self.assertEqual([x["user_id"] for x in result["results"]], [402])
        self.assertNotIn("credits", result["results"][0])

    def test_friend_request_acceptance_and_private_chat(self):
        self.assertTrue(friend_action(401, "request", target_id=402)["ok"])
        self.assertEqual(len(friends_overview(402)["incoming"]), 1)
        self.assertTrue(friend_action(402, "accept", target_id=401)["ok"])
        self.assertEqual(len(friends_overview(401)["friends"]), 1)
        self.assertTrue(friend_action(401, "send", target_id=402, message="Привет!")["ok"])
        chat = friend_action(402, "read", target_id=401)
        self.assertEqual(chat["messages"][0]["body"], "Привет!")
        self.assertFalse(chat["messages"][0]["from_me"])

    def test_non_friend_cannot_send_or_read_messages(self):
        self.assertEqual(friend_action(401, "send", target_id=403, message="secret")["error"], "players_not_friends")
        self.assertEqual(friend_action(401, "read", target_id=403)["error"], "players_not_friends")

    def test_declined_request_can_be_sent_again(self):
        friend_action(401, "request", target_id=402)
        self.assertTrue(friend_action(402, "decline", target_id=401)["ok"])
        self.assertTrue(friend_action(401, "request", target_id=402)["ok"])

    def test_message_length_is_limited(self):
        friend_action(401, "request", target_id=402)
        friend_action(402, "accept", target_id=401)
        self.assertEqual(friend_action(401, "send", target_id=402, message="x" * 501)["error"], "invalid_private_message")


if __name__ == "__main__":
    unittest.main()
