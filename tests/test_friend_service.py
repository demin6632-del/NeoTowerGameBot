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

    def test_friend_mutations_lock_both_player_rows_on_postgres(self):
        import sqlite3
        statements = []

        class TrackingConnection:
            def __init__(self):
                self.inner = sqlite3.connect(database.DATABASE)
                self.inner.row_factory = sqlite3.Row

            def execute(self, query, params=()):
                if "FOR UPDATE" in query:
                    statements.append((query, params))
                    query = query.replace(" FOR UPDATE", "")
                return self.inner.execute(query, params)

            def commit(self):
                return self.inner.commit()

            def rollback(self):
                return self.inner.rollback()

            def close(self):
                return self.inner.close()

        with patch.object(database, "DATABASE_URL", "postgres://test"):
            with patch("friend_service.connect", side_effect=TrackingConnection):
                result = friend_action(402, "request", target_id=401)
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(statements), 1)
        query, params = statements[0]
        self.assertIn("SELECT id FROM players WHERE id IN (?,?) ORDER BY id", query)
        self.assertEqual(params, (401, 402))


if __name__ == "__main__":
    unittest.main()
