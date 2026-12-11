import os
import tempfile
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db
from party_service import create_party, join_party, leave_party, party_overview
from party_expedition_service import party_expedition_action


class IndependentPartyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "parties.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
        for item in self.patches:
            item.start()
        init_db()
        for uid in range(101, 106):
            create_player(uid, "Player" + str(uid), "cyborg", 120, 12, 8)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_party_can_be_created_and_joined_without_guild_membership(self):
        created = create_party(101)
        self.assertTrue(created["ok"])
        self.assertEqual(len(created["invite_code"]), 6)
        joined = join_party(102, created["invite_code"].lower())
        self.assertTrue(joined["ok"])
        overview = party_overview(102)["party"]
        self.assertEqual(overview["member_count"], 2)
        self.assertEqual({member["user_id"] for member in overview["members"]}, {101, 102})
        self.assertTrue(overview["is_leader"] is False)

    def test_player_can_belong_to_only_one_party(self):
        first = create_party(101)
        second = create_party(102)
        self.assertEqual(join_party(102, first["invite_code"])["error"], "already_in_party")
        self.assertEqual(join_party(101, second["invite_code"])["error"], "already_in_party")
        self.assertEqual(create_party(102)["error"], "already_in_party")

    def test_party_has_a_four_player_limit(self):
        created = create_party(101)
        for uid in (102, 103, 104):
            self.assertTrue(join_party(uid, created["invite_code"])["ok"])
        self.assertEqual(join_party(105, created["invite_code"])["error"], "party_full")
        self.assertEqual(party_overview(101)["party"]["member_count"], 4)

    def test_leader_leaving_transfers_leadership_to_oldest_member(self):
        created = create_party(101)
        join_party(102, created["invite_code"])
        join_party(103, created["invite_code"])
        self.assertTrue(leave_party(101)["ok"])
        overview = party_overview(102)["party"]
        self.assertEqual(overview["leader_id"], 102)
        self.assertTrue(overview["is_leader"])
        self.assertEqual(len(overview["members"]), 2)

    def test_last_member_leaving_disbands_party(self):
        create_party(101)
        self.assertTrue(leave_party(101)["ok"])
        self.assertIsNone(party_overview(101)["party"])
        self.assertEqual(leave_party(101)["error"], "not_in_party")

    def test_new_members_cannot_join_during_recruiting_or_active_expedition(self):
        created = create_party(101)
        self.assertTrue(join_party(102, created["invite_code"])["ok"])
        self.assertTrue(party_expedition_action(101, "start")["ok"])
        self.assertTrue(party_expedition_action(102, "join")["ok"])
        self.assertEqual(join_party(103, created["invite_code"])["error"], "party_expedition_active")
        self.assertTrue(party_expedition_action(101, "depart")["ok"])
        self.assertEqual(join_party(104, created["invite_code"])["error"], "party_expedition_active")

    def test_player_row_is_locked_for_party_mutations_on_postgres(self):
        import sqlite3
        from party_service import create_party, join_party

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
            def commit(self): return self.inner.commit()
            def rollback(self): return self.inner.rollback()
            def close(self): return self.inner.close()

        with patch.object(database, "DATABASE_URL", "postgres://test"):
            with patch("party_service.connect", side_effect=TrackingConnection):
                created = create_party(101)
                self.assertTrue(created["ok"])
                joined = join_party(102, created["invite_code"])
                self.assertTrue(joined["ok"])
        self.assertGreaterEqual(sum("FROM players WHERE id=?" in q for q in statements), 2)

    def test_invalid_invitation_codes_are_rejected(self):
        self.assertEqual(join_party(101, "bad!")["error"], "invalid_party_code")
        self.assertEqual(join_party(101, "ABCDEF")["error"], "party_not_found")


if __name__ == "__main__":
    unittest.main()
