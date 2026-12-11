import os
import tempfile
import time
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db
from guild_service import create_guild, join_guild
from world_boss_service import world_boss_attack, world_boss_overview


class WorldBossTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(database, "DATABASE", os.path.join(self.temp.name, "boss.db")),
                        patch.object(database, "DATABASE_URL", None)]
        for item in self.patches:
            item.start()
        init_db()
        create_player(101, "GuildOne", "cyborg", 120, 20, 10)
        create_player(102, "GuildTwo", "ninja", 100, 15, 8)
        create_player(201, "Solo", "psionic", 110, 12, 9)
        self.guild = create_guild(101, "Пепельные клинки")["guild_id"]
        self.other = create_guild(102, "Стражи разлома")["guild_id"]

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_world_boss_is_shared_between_guilds_and_solo_players(self):
        first = world_boss_attack(101)
        second = world_boss_attack(102)
        solo = world_boss_attack(201)
        self.assertTrue(first["ok"] and second["ok"] and solo["ok"])
        overview = world_boss_overview(201)
        self.assertEqual(overview["participants"], 3)
        self.assertEqual(overview["guild_ranking"][0]["name"], "Пепельные клинки")
        self.assertEqual(overview["player_ranking"][0]["name"], "GuildOne")
        self.assertEqual(overview["my_rank"], 3)
        self.assertEqual(world_boss_overview(101)["my_rank"], 1)
        self.assertIsNone(world_boss_overview(999)["my_rank"])


    def test_postgres_boss_attack_locks_shared_event_row(self):
        statements = []
        class TrackingConnection:
            def __init__(self):
                self.inner = database.sqlite3.connect(database.DATABASE)
                self.inner.row_factory = database.sqlite3.Row
            def execute(self, query, params=()):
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
            with patch("world_boss_service.connect", side_effect=TrackingConnection):
                result = world_boss_attack(101)
        self.assertTrue(result["ok"], result)
        self.assertTrue(any("world_boss_events" in query for query in statements))

    def test_each_player_can_attack_only_once_per_week(self):
        self.assertTrue(world_boss_attack(101)["ok"])
        self.assertEqual(world_boss_attack(101)["error"], "world_boss_action_used")

    def test_boss_victory_settles_rewards_once_and_rewards_top_guild(self):
        world_boss_overview(101)
        db = database.connect()
        event = db.execute("SELECT * FROM world_boss_events").fetchone()
        db.execute("UPDATE world_boss_events SET current_hp=1 WHERE event_id=?", (event["event_id"],))
        db.commit()
        db.close()
        result = world_boss_attack(101)
        self.assertEqual(result["outcome"], "victory")
        db = database.connect()
        status = db.execute("SELECT status FROM world_boss_events").fetchone()["status"]
        player = db.execute("SELECT credits,xp FROM players WHERE id=101").fetchone()
        guild = db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?", (self.guild,)).fetchone()
        self.assertEqual(status, "defeated")
        self.assertGreater(player["credits"], 0)
        self.assertGreater(player["xp"], 0)
        self.assertEqual((guild["treasury"], guild["guild_xp"]), (500, 300))
        db.close()
        overview = world_boss_overview(101)
        self.assertEqual(overview["status"], "defeated")
        db = database.connect()
        self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM world_boss_rewards").fetchone()["n"], 1)
        db.close()

    def test_expired_event_pays_participants_and_closes(self):
        world_boss_attack(101)
        db = database.connect()
        db.execute("UPDATE world_boss_events SET ends_at=?",
                   (int(time.time()) - 1,))
        db.commit()
        db.close()
        result = world_boss_overview(101)
        self.assertEqual(result["status"], "expired")
        self.assertEqual(result["participants"], 1)

    def test_expired_boss_does_not_award_guild_victory_bonus(self):
        world_boss_attack(101)
        db = database.connect()
        db.execute("UPDATE world_boss_events SET ends_at=?", (int(time.time()) - 1,))
        before = db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?", (self.guild,)).fetchone()
        db.commit()
        db.close()

        result = world_boss_overview(101)
        self.assertEqual(result["status"], "expired")
        db = database.connect()
        after = db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?", (self.guild,)).fetchone()
        reward_count = db.execute("SELECT COUNT(*) AS n FROM world_boss_rewards").fetchone()["n"]
        db.close()
        self.assertEqual((after["treasury"], after["guild_xp"]), (before["treasury"], before["guild_xp"]))
        self.assertEqual(reward_count, 1)


if __name__ == "__main__":
    unittest.main()
