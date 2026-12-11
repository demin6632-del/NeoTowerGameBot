import os
import tempfile
import time
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db
from guild_service import create_guild
from world_event_service import world_event_contribute, world_event_overview


class WorldEventTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "events.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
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

    def test_event_is_shared_by_guilds_and_solo_players(self):
        self.assertTrue(world_event_contribute(101)["ok"])
        self.assertTrue(world_event_contribute(102)["ok"])
        self.assertTrue(world_event_contribute(201)["ok"])
        overview = world_event_overview(201)
        self.assertEqual(overview["participants"], 3)
        self.assertEqual(overview["my_rank"], 3)
        self.assertEqual(overview["guild_ranking"][0]["name"], "Пепельные клинки")
        self.assertEqual(world_event_overview(101)["my_rank"], 1)

    def test_player_can_contribute_only_once(self):
        self.assertTrue(world_event_contribute(101)["ok"])
        self.assertEqual(world_event_contribute(101)["error"], "world_event_action_used")

    def test_completion_rewards_are_granted_once_and_guild_wins_bonus(self):
        world_event_overview(101)
        db = database.connect()
        event = db.execute("SELECT * FROM world_events").fetchone()
        db.execute("UPDATE world_events SET current_score=? WHERE event_id=?",
                   (int(event["target_score"]) - 1, event["event_id"]))
        db.commit()
        db.close()
        result = world_event_contribute(101)
        self.assertEqual(result["outcome"], "completed")
        db = database.connect()
        player = db.execute("SELECT credits,xp FROM players WHERE id=101").fetchone()
        guild = db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?", (self.guild,)).fetchone()
        self.assertGreater(player["credits"], 0)
        self.assertGreater(player["xp"], 0)
        self.assertEqual((guild["treasury"], guild["guild_xp"]), (400, 250))
        self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM world_event_rewards").fetchone()["n"], 1)
        db.close()
        self.assertEqual(world_event_overview(101)["status"], "completed")

    def test_expired_event_settles_and_pays_participants_once(self):
        world_event_contribute(101)
        db = database.connect()
        db.execute("UPDATE world_events SET ends_at=?", (int(time.time()) - 1,))
        db.commit()
        db.close()
        overview = world_event_overview(101)
        self.assertEqual(overview["status"], "expired")
        db = database.connect()
        self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM world_event_rewards").fetchone()["n"], 1)
        db.close()

    def test_contribution_locks_shared_event_rows_on_postgres(self):
        import sqlite3
        from world_event_service import world_event_contribute

        statements = []

        class TrackingConnection:
            def __init__(self):
                self.inner = sqlite3.connect(database.DATABASE)
                self.inner.row_factory = sqlite3.Row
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
            with patch("world_event_service.connect", side_effect=TrackingConnection):
                result = world_event_contribute(201)
        self.assertTrue(result["ok"], result)
        self.assertTrue(any("ends_at<=?" in q and "world_events" in q for q in statements))
        self.assertTrue(any("WHERE event_id=?" in q and "world_events" in q for q in statements))

    def test_missing_player_is_rejected(self):
        self.assertEqual(world_event_contribute(999)["error"], "player_not_found")


if __name__ == "__main__":
    unittest.main()
