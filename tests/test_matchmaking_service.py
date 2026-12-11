import os
import tempfile
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db
from matchmaking_service import matchmaking_action
from party_service import party_overview


class PublicMatchmakingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "matchmaking.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
        for item in self.patches:
            item.start()
        init_db()
        for uid in range(301, 306):
            create_player(uid, "Player" + str(uid), "cyborg", 120, 20, 8)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_two_matching_players_are_grouped_into_a_party(self):
        first = matchmaking_action(301, "join", "normal", "ashlands")
        self.assertEqual(first["status"], "waiting")
        second = matchmaking_action(302, "join", "normal", "ashlands")
        self.assertEqual(second["status"], "matched")
        self.assertEqual(set(second["members"]), {301, 302})
        party = party_overview(301)["party"]
        self.assertEqual(party["member_count"], 2)
        self.assertEqual(party["invite_code"], second["party_code"])
        self.assertEqual(party_overview(302)["party"]["id"], party["id"])

    def test_queue_isolated_by_region_and_difficulty(self):
        matchmaking_action(301, "join", "normal", "ashlands")
        result = matchmaking_action(302, "join", "hard", "ashlands")
        self.assertEqual(result["status"], "waiting")
        self.assertIsNone(party_overview(301)["party"])
        self.assertIsNone(party_overview(302)["party"])

    def test_player_can_cancel_waiting_queue(self):
        matchmaking_action(301, "join", "normal", "ashlands")
        self.assertEqual(matchmaking_action(301, "status")["status"], "waiting")
        self.assertEqual(matchmaking_action(301, "leave")["status"], "idle")
        self.assertEqual(matchmaking_action(301, "status")["status"], "idle")

    def test_queue_mutation_uses_postgres_transaction_advisory_lock(self):
        import sqlite3
        statements = []

        class TrackingConnection:
            def __init__(self):
                self.inner = sqlite3.connect(database.DATABASE)
                self.inner.row_factory = sqlite3.Row

            def execute(self, query, params=()):
                if "pg_advisory_xact_lock" in query:
                    statements.append(query)
                    return self.inner.execute("SELECT 1")
                if "FOR UPDATE" in query:
                    query = query.replace(" FOR UPDATE", "")
                return self.inner.execute(query, params)

            def commit(self):
                return self.inner.commit()

            def rollback(self):
                return self.inner.rollback()

            def close(self):
                return self.inner.close()

        with patch.object(database, "DATABASE_URL", "postgres://test"):
            with patch("matchmaking_service.connect", side_effect=TrackingConnection):
                result = matchmaking_action(305, "join", "normal", "rift")
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(len(statements), 1)

    def test_queue_join_locks_player_row_on_postgres(self):
        import sqlite3
        statements = []

        class TrackingConnection:
            def __init__(self):
                self.inner = sqlite3.connect(database.DATABASE)
                self.inner.row_factory = sqlite3.Row

            def execute(self, query, params=()):
                if "pg_advisory_xact_lock" in query:
                    statements.append(query)
                    return self.inner.execute("SELECT 1")
                if "FOR UPDATE" in query:
                    statements.append(query)
                    query = query.replace(" FOR UPDATE", "")
                return self.inner.execute(query, params)

            def commit(self):
                return self.inner.commit()

            def rollback(self):
                return self.inner.rollback()

            def close(self):
                return self.inner.close()

        with patch.object(database, "DATABASE_URL", "postgres://test"):
            with patch("matchmaking_service.connect", side_effect=TrackingConnection):
                result = matchmaking_action(305, "join", "normal", "rift")
        self.assertTrue(result["ok"], result)
        self.assertTrue(any("FROM players WHERE id=?" in q for q in statements))

    def test_party_member_cannot_enter_public_queue(self):
        from party_service import create_party
        create_party(301)
        self.assertEqual(matchmaking_action(301, "join")["error"], "already_in_party")


if __name__ == "__main__":
    unittest.main()
