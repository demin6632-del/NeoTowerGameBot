import json
import os
import tempfile
import unittest

import database
from heroes import HEROES
from pvp_service import create_duel_challenge, duel_action, duel_overview


class PvPDuelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp.name, "pvp.db")
        database.init_db()
        for uid, name, hero in ((101, "DuelA", "cyborg"), (202, "DuelB", "ninja"), (303, "Outsider", "psionic")):
            stats = HEROES[hero]
            database.create_player(uid, name, hero, stats["hp"], stats["damage"], stats["armor"])
        db = database.connect()
        db.execute("INSERT INTO guilds(guild_id,name,leader_id,created_at) VALUES(?,?,?,?)",
                   ("GUILD001", "Арена", 101, 1))
        for uid, role in ((101, "leader"), (202, "member")):
            db.execute("INSERT INTO guild_members(user_id,guild_id,role,joined_at) VALUES(?,?,?,?)",
                       (uid, "GUILD001", role, 1))
        db.commit()
        db.close()

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp.cleanup()

    def test_only_same_guild_members_can_challenge(self):
        self.assertEqual(create_duel_challenge(101, 303)["error"], "duel_same_guild_required")
        self.assertTrue(create_duel_challenge(101, 202)["ok"])

    def test_accept_and_turn_based_attack(self):
        challenge = create_duel_challenge(101, 202)
        duel_id = challenge["duel_id"]
        accepted = duel_action(202, duel_id, "accept")
        self.assertEqual(accepted["status"], "active")
        self.assertEqual(duel_action(202, duel_id, "attack")["error"], "not_your_duel_turn")
        attack = duel_action(101, duel_id, "attack")
        self.assertEqual(attack["status"], "active")
        self.assertLess(attack["state"]["opponent"]["hp"], attack["state"]["opponent"]["max_hp"])

    def test_skill_is_once_per_duel_and_does_not_change_player_save(self):
        duel_id = create_duel_challenge(101, 202)["duel_id"]
        duel_action(202, duel_id, "accept")
        before = dict(database.get_player(101))
        first = duel_action(101, duel_id, "skill")
        self.assertTrue(first["ok"])
        self.assertEqual(duel_action(101, duel_id, "attack")["error"], "not_your_duel_turn")
        after = dict(database.get_player(101))
        self.assertEqual(before["hp"], after["hp"])
        self.assertEqual(before["credits"], after["credits"])
        self.assertEqual(before["xp"], after["xp"])

    def test_pending_challenge_blocks_second_active_duel(self):
        self.assertTrue(create_duel_challenge(101, 202)["ok"])
        self.assertEqual(create_duel_challenge(202, 101)["error"], "duel_already_active")

    def test_expired_pending_challenge_does_not_block_new_duel(self):
        import time
        first = create_duel_challenge(101, 202)
        db = database.connect()
        db.execute("UPDATE pvp_duels SET created_at=? WHERE duel_id=?", (int(time.time()) - 86401, first["duel_id"]))
        db.commit()
        db.close()
        second = create_duel_challenge(202, 101)
        self.assertTrue(second["ok"])
        db = database.connect()
        old = db.execute("SELECT status FROM pvp_duels WHERE duel_id=?", (first["duel_id"],)).fetchone()
        db.close()
        self.assertEqual(old["status"], "expired")

    def test_expired_pending_challenge_cannot_be_accepted(self):
        import time
        duel_id = create_duel_challenge(101, 202)["duel_id"]
        db = database.connect()
        db.execute("UPDATE pvp_duels SET created_at=? WHERE duel_id=?",
                   (int(time.time()) - 86401, duel_id))
        db.commit()
        db.close()

        result = duel_action(202, duel_id, "accept")
        self.assertEqual(result["error"], "duel_response_unavailable")
        db = database.connect()
        status = db.execute("SELECT status FROM pvp_duels WHERE duel_id=?", (duel_id,)).fetchone()["status"]
        db.close()
        self.assertEqual(status, "expired")

    def test_declined_challenge_disappears_from_overview(self):
        duel_id = create_duel_challenge(101, 202)["duel_id"]
        self.assertTrue(duel_action(202, duel_id, "decline")["ok"])
        self.assertEqual(duel_overview(101), [])


if __name__ == "__main__":
    unittest.main()
