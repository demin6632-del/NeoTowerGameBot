"""Concurrency regression tests for replay-sensitive economy operations."""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import database
from heroes import HEROES


class EconomyReplayConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "economy-concurrency.sqlite3")
        self.database_patch = patch.object(database, "DATABASE", self.database_path)
        self.url_patch = patch.object(database, "DATABASE_URL", None)
        self.database_patch.start()
        self.url_patch.start()
        database.init_db()
        hero = HEROES["cyborg"]
        for user_id in (700101, 700102):
            database.create_player(
                user_id, f"Concurrency{user_id}", "cyborg",
                hero["hp"], hero["damage"], hero["armor"],
            )
            database.set_story_progress(user_id, 0, [])

    def tearDown(self):
        self.url_patch.stop()
        self.database_patch.stop()
        self.temp_dir.cleanup()

    def run_concurrently(self, callback, count=16):
        with ThreadPoolExecutor(max_workers=count) as pool:
            return list(pool.map(lambda _index: callback(), range(count)))

    def test_daily_reward_parallel_replay_grants_once(self):
        results = self.run_concurrently(
            lambda: database.claim_daily_reward(700101, "2026-12-13", 30, 40)
        )

        self.assertEqual(sum(bool(result) for result in results), 1)
        player = database.get_player(700101)
        self.assertEqual((player["xp"], player["credits"]), (30, 40))

    def test_story_reward_parallel_replay_grants_once(self):
        results = self.run_concurrently(
            lambda: database.grant_reward_once(
                700101, "concurrency_reward_once", xp=35, credits=17,
                item="scrap_metal",
            )
        )

        self.assertEqual(sum(bool(result) for result in results), 1)
        player = database.get_player(700101)
        self.assertEqual((player["xp"], player["credits"]), (35, 17))
        self.assertEqual(database.get_inventory(700101).count("scrap_metal"), 1)

    def test_global_promo_limit_survives_parallel_redemption(self):
        self.assertTrue(database.create_promo_code("RACEONE", 100, 25, max_uses=1))

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(database.redeem_promo_code, user_id, "RACEONE")
                for user_id in (700101, 700102)
            ]
            results = [future.result() for future in futures]

        self.assertEqual(sum(result["status"] == "success" for result in results), 1)
        self.assertEqual(
            sum(result["status"] == "exhausted" for result in results), 1
        )
        db = database.connect()
        try:
            promo = db.execute(
                "SELECT uses FROM promo_codes WHERE code='RACEONE'"
            ).fetchone()
            credits = db.execute(
                "SELECT SUM(credits) AS total FROM players WHERE id IN (?,?)",
                (700101, 700102),
            ).fetchone()["total"]
        finally:
            db.close()
        self.assertEqual(promo["uses"], 1)
        self.assertEqual(credits, 100)


if __name__ == "__main__":
    unittest.main()
