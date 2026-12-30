import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class WinterShardExchangeTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "winter-shop.sqlite3"
        connection = sqlite3.connect(self.db_path)
        connection.execute(
            "CREATE TABLE players (id INTEGER PRIMARY KEY, inventory TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO players (id, inventory) VALUES (?, ?)",
            (42, "iron_sword,snowflake_shard,snowflake_shard,snowflake_shard"),
        )
        connection.commit()
        connection.close()

        def connect_test_db():
            connection = sqlite3.connect(self.db_path, timeout=30)
            connection.row_factory = sqlite3.Row
            return connection

        self.connect_patch = patch("database.connect", side_effect=connect_test_db)
        self.connect_patch.start()
        self.addCleanup(self.connect_patch.stop)

    def tearDown(self):
        self.temp_dir.cleanup()

    def inventory(self):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(
                "SELECT inventory FROM players WHERE id=42"
            ).fetchone()[0].split(",")
        finally:
            connection.close()

    def test_successful_exchange_spends_shards_and_grants_item_atomically(self):
        result = database.exchange_winter_shards(42, "winter_sabre", 3)
        self.assertEqual(result, {"ok": True, "remaining_shards": 0})
        self.assertEqual(self.inventory(), ["iron_sword", "winter_sabre"])

    def test_insufficient_shards_do_not_change_inventory(self):
        before = self.inventory()
        result = database.exchange_winter_shards(42, "winter_sabre", 4)
        self.assertEqual(result, "insufficient_snowflake_shards")
        self.assertEqual(self.inventory(), before)

    def test_unique_item_cannot_be_purchased_twice(self):
        database.exchange_winter_shards(42, "winter_sabre", 3)
        before = self.inventory()
        result = database.exchange_winter_shards(42, "winter_sabre", 3)
        self.assertEqual(result, "winter_item_already_owned")
        self.assertEqual(self.inventory(), before)

    def test_consumables_can_stack(self):
        result = database.exchange_winter_shards(42, "health_potion", 1, quantity=2)
        self.assertEqual(result, {"ok": True, "remaining_shards": 1})
        self.assertEqual(self.inventory().count("health_potion"), 2)


if __name__ == "__main__":
    unittest.main()
