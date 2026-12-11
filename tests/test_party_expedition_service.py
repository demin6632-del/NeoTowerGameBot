import os
import tempfile
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db, connect
from party_service import create_party, join_party, leave_party
from party_expedition_service import party_expedition_action, party_expedition_overview


class IndependentPartyExpeditionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "party-expeditions.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
        for item in self.patches:
            item.start()
        init_db()
        create_player(201, "Leader", "cyborg", 120, 100, 20)
        create_player(202, "Ninja", "ninja", 120, 100, 10)
        create_player(203, "Outsider", "psionic", 120, 80, 10)
        party = create_party(201)
        self.party_code = party["invite_code"]
        join_party(202, self.party_code)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def _open_expedition(self, difficulty="normal"):
        started = party_expedition_action(201, "start", difficulty=difficulty, region="ashlands")
        self.assertTrue(started["ok"])
        self.assertTrue(party_expedition_action(202, "join")["ok"])
        self.assertTrue(party_expedition_action(201, "depart")["ok"])
        self.assertEqual(party_expedition_action(201, "route", "safe")["outcome"], "vote_pending")
        self.assertEqual(party_expedition_action(202, "route", "safe")["outcome"], "route_selected")
        self.assertEqual(party_expedition_action(201, "hazard", "disarm")["outcome"], "vote_pending")
        self.assertEqual(party_expedition_action(202, "hazard", "disarm")["outcome"], "boss_unlocked")

    def test_leader_only_start_and_minimum_two_members(self):
        self.assertEqual(party_expedition_action(202, "start")["error"], "party_leader_only")
        party_expedition_action(201, "start")
        self.assertEqual(party_expedition_action(201, "depart")["error"], "expedition_needs_two")

    def test_party_cannot_be_disbanded_during_recruitment_but_leader_can_cancel(self):
        self.assertTrue(party_expedition_action(201, "start")["ok"])
        self.assertEqual(leave_party(201)["error"], "party_expedition_active")
        self.assertTrue(party_expedition_action(201, "cancel")["ok"])
        self.assertTrue(leave_party(201)["ok"])

    def test_expedition_is_independent_from_guild_membership(self):
        self._open_expedition()
        overview = party_expedition_overview(201)["expedition"]
        self.assertEqual(overview["status"], "active")
        self.assertEqual(overview["stage"], 2)
        self.assertEqual(len(overview["participants"]), 2)
        self.assertEqual(overview["region"], "ashlands")

    def test_only_party_members_can_join_or_act(self):
        self._open_expedition()
        self.assertEqual(party_expedition_action(203, "attack")["error"], "not_in_party")

    def test_difficulty_scales_boss_health(self):
        self._open_expedition("hard")
        overview = party_expedition_overview(201)["expedition"]
        self.assertEqual(overview["difficulty"], "hard")
        self.assertGreaterEqual(overview["max_hp"], 1400)

    def test_psionic_role_can_heal_the_party_once(self):
        join_party(203, self.party_code)
        party_expedition_action(201, "start")
        party_expedition_action(202, "join")
        party_expedition_action(203, "join")
        party_expedition_action(201, "depart")
        for uid in (201, 202, 203):
            party_expedition_action(uid, "route", "safe")
        for uid in (201, 202, 203):
            party_expedition_action(uid, "hazard", "disarm")
        before = party_expedition_overview(201)["expedition"]
        self.assertTrue(before["can_support"] is False)
        party_expedition_action(201, "attack")
        party_expedition_action(202, "attack")
        party_expedition_action(203, "attack")
        after_round = party_expedition_overview(203)["expedition"]
        self.assertTrue(after_round["can_support"])
        healed = party_expedition_action(203, "support")
        self.assertTrue(healed["ok"])
        self.assertGreater(healed["healed"], 0)
        self.assertEqual(party_expedition_action(203, "support")["error"], "expedition_support_used")

    def test_dungeon_requires_three_bosses_before_rewards(self):
        self._open_expedition()
        first = party_expedition_overview(201)["expedition"]
        self.assertEqual(first["boss_number"], 1)
        self.assertEqual(first["boss_total"], 3)
        outcome = None
        for _ in range(80):
            overview = party_expedition_overview(201)["expedition"]
            actor = 201 if _ % 2 == 0 else 202
            outcome = party_expedition_action(actor, "attack")["outcome"]
            current = party_expedition_overview(201)["expedition"]
            if current["stage"] == 3:
                self.assertEqual(current["boss_number"], 2)
                self.assertEqual(current["status"], "active")
                self.assertEqual(current["enemy_name"], "Пепельный палач")
                break
        else:
            self.fail("first boss did not advance to the second")
        db = connect()
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM party_expedition_rewards").fetchone()["count"], 0)
        finally:
            db.close()
        for index in range(120):
            current = party_expedition_overview(201)["expedition"]
            actor = 201 if current["is_my_turn"] else 202
            result = party_expedition_action(actor, "attack")
            self.assertTrue(result["ok"], result)
            if result["outcome"] == "victory":
                break
        else:
            self.fail("final boss was not defeated")
        finished = party_expedition_overview(201)["expedition"]
        self.assertEqual(finished["status"], "completed")
        self.assertEqual(finished["boss_number"], 3)
        db = connect()
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM party_expedition_rewards").fetchone()["count"], 2)
        finally:
            db.close()

    def test_victory_rewards_are_paid_once_to_each_participant(self):
        self._open_expedition()
        outcome = None
        for _ in range(40):
            actor = 201 if _ % 2 == 0 else 202
            result = party_expedition_action(actor, "attack")
            self.assertTrue(result["ok"], result)
            outcome = result["outcome"]
            if outcome == "victory":
                break
        self.assertEqual(outcome, "victory")
        db = connect()
        try:
            rewards = db.execute(
                "SELECT user_id,credits,xp FROM party_expedition_rewards ORDER BY user_id"
            ).fetchall()
            self.assertEqual([int(row["user_id"]) for row in rewards], [201, 202])
            for uid in (201, 202):
                player = db.execute("SELECT credits,xp FROM players WHERE id=?", (uid,)).fetchone()
                self.assertGreater(int(player["credits"]), 0)
                self.assertGreater(int(player["xp"]), 0)
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM party_expedition_rewards").fetchone()["count"], 2)
        finally:
            db.close()
        self.assertEqual(party_expedition_overview(201)["expedition"]["status"], "completed")


if __name__ == "__main__":
    unittest.main()
