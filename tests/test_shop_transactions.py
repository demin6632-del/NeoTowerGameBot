import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class ShopTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "shop.sqlite3"
        connection = sqlite3.connect(self.db_path)
        connection.executescript(
            """
            CREATE TABLE players (
                id INTEGER PRIMARY KEY,
                credits INTEGER NOT NULL,
                inventory TEXT NOT NULL,
                equipment TEXT NOT NULL
            );
            INSERT INTO players VALUES (42, 2000, 'iron_sword', 'iron_sword');
            """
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

    def read_player(self):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(
                "SELECT credits, inventory, equipment FROM players WHERE id=42"
            ).fetchone()
        finally:
            connection.close()

    def test_purchase_charges_and_adds_item_together(self):
        self.assertTrue(database.buy_item(42, "steel_sword", 1200))
        credits, inventory, equipment = self.read_player()
        self.assertEqual(credits, 800)
        self.assertEqual(inventory, "iron_sword,steel_sword")
        self.assertEqual(equipment, "iron_sword")

    def test_purchase_rejects_duplicate_without_charging(self):
        self.assertFalse(database.buy_item(42, "iron_sword", 100))
        self.assertEqual(self.read_player(), (2000, "iron_sword", "iron_sword"))

    def test_purchase_rejects_insufficient_funds_without_adding_item(self):
        self.assertFalse(database.buy_item(42, "abyss_blade", 3000))
        self.assertEqual(self.read_player(), (2000, "iron_sword", "iron_sword"))

    def test_consumables_can_be_purchased_multiple_times(self):
        self.assertTrue(database.buy_item(42, "health_potion", 100))
        self.assertTrue(database.buy_item(42, "health_potion", 100))
        credits, inventory, _ = self.read_player()
        self.assertEqual(credits, 1800)
        self.assertEqual(inventory, "iron_sword,health_potion,health_potion")

    def test_sale_removes_item_and_adds_credits_together(self):
        connection = sqlite3.connect(self.db_path)
        connection.execute(
            "UPDATE players SET inventory='iron_sword,steel_sword', equipment='steel_sword' WHERE id=42"
        )
        connection.commit()
        connection.close()

        self.assertTrue(database.sell_item(42, "steel_sword", 600))
        self.assertEqual(self.read_player(), (2600, "iron_sword", ""))

    def test_sale_of_missing_item_does_not_change_balance(self):
        self.assertFalse(database.sell_item(42, "steel_sword", 600))
        self.assertEqual(self.read_player(), (2000, "iron_sword", "iron_sword"))


if __name__ == "__main__":
    unittest.main()
