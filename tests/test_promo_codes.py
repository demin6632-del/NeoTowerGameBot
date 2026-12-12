import os
import sqlite3
import tempfile
import unittest

import database


class PromoCodeDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_database = database.DATABASE
        self.previous_database_url = database.DATABASE_URL
        database.DATABASE = os.path.join(self.temp_dir.name, "promo-tests.sqlite3")
        database.DATABASE_URL = None
        with sqlite3.connect(database.DATABASE) as db:
            db.executescript(
                """
                CREATE TABLE players(
                    id INTEGER PRIMARY KEY,
                    xp INTEGER NOT NULL,
                    level INTEGER NOT NULL,
                    hp INTEGER NOT NULL,
                    current_hp INTEGER NOT NULL,
                    damage INTEGER NOT NULL,
                    armor INTEGER NOT NULL,
                    credits INTEGER NOT NULL
                );
                CREATE TABLE promo_codes(
                    code TEXT PRIMARY KEY,
                    credits INTEGER NOT NULL DEFAULT 0,
                    xp INTEGER NOT NULL DEFAULT 0,
                    max_uses INTEGER NOT NULL,
                    uses INTEGER NOT NULL DEFAULT 0,
                    expires_at INTEGER,
                    created_by INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE promo_redemptions(
                    code TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    redeemed_at INTEGER NOT NULL,
                    PRIMARY KEY(code,user_id)
                );
                INSERT INTO players VALUES(101,490,1,100,50,10,5,20);
                INSERT INTO players VALUES(202,0,1,100,100,10,5,0);
                """
            )

    def tearDown(self):
        database.DATABASE = self.previous_database
        database.DATABASE_URL = self.previous_database_url
        self.temp_dir.cleanup()

    def test_redeem_grants_credits_xp_and_level_growth_once(self):
        self.assertTrue(database.create_promo_code("ABYSS500", 100, 20, 10))
        result = database.redeem_promo_code(101, "abyss500")
        self.assertEqual(result, {
            "status": "success", "code": "ABYSS500", "credits": 100, "xp": 20
        })
        player = database.connect()
        try:
            row = player.execute(
                "SELECT xp,level,hp,current_hp,damage,armor,credits FROM players WHERE id=?",
                (101,),
            ).fetchone()
            self.assertEqual(
                tuple(row[key] for key in ("xp","level","hp","current_hp","damage","armor","credits")),
                (510,2,120,70,15,8,120),
            )
        finally:
            player.close()
        self.assertEqual(database.redeem_promo_code(101, "ABYSS500")["status"], "already_used")

    def test_global_use_limit_is_enforced(self):
        database.create_promo_code("ONEUSE", 25, 0, 1)
        self.assertEqual(database.redeem_promo_code(101, "ONEUSE")["status"], "success")
        self.assertEqual(database.redeem_promo_code(202, "ONEUSE")["status"], "exhausted")

    def test_expired_code_is_rejected(self):
        database.create_promo_code("OLD", 10, 0, 10, expires_at=1)
        self.assertEqual(database.redeem_promo_code(101, "OLD")["status"], "expired")

    def test_duplicate_code_cannot_overwrite_existing_reward(self):
        self.assertTrue(database.create_promo_code("UNIQUE", 10, 0, 5))
        self.assertFalse(database.create_promo_code("unique", 999, 999, 5))
        self.assertEqual(database.redeem_promo_code(101, "UNIQUE")["credits"], 10)


if __name__ == "__main__":
    unittest.main()
