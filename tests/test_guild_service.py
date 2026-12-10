import os
import tempfile
import unittest
from unittest.mock import patch

import database
from database import create_player, get_inventory, init_db, add_item
from guild_service import (
    accept_trade, create_guild, create_trade_offer, guild_overview,
    join_guild, leave_guild, post_guild_message,
)


class GuildAndTradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "social.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
        for item in self.patches:
            item.start()
        init_db()
        create_player(101, "Leader", "cyborg", 120, 12, 8)
        create_player(102, "Member", "ninja", 100, 14, 6)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_create_join_board_and_leave_guild(self):
        created = create_guild(101, "Пепельный дозор")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertEqual(len(guild_overview(101)["members"]), 2)
        self.assertFalse(leave_guild(101)["ok"])
        self.assertTrue(post_guild_message(102, "Всем привет!")["ok"])
        self.assertEqual(guild_overview(101)["messages"][0]["message"], "Всем привет!")
        self.assertTrue(leave_guild(102)["ok"])
        self.assertTrue(leave_guild(101)["ok"])
        self.assertIsNone(guild_overview(101)["guild"])

    def test_player_cannot_join_two_guilds(self):
        first = create_guild(101, "Первый дозор")
        second = create_guild(102, "Второй дозор")
        self.assertTrue(first["ok"])
        self.assertFalse(join_guild(101, second["guild_id"])["ok"])

    def test_trade_moves_item_once_between_players(self):
        self.assertTrue(add_item(101, "health_potion"))
        offer = create_trade_offer(101, "health_potion")
        self.assertTrue(offer["ok"])
        accepted = accept_trade(102, offer["offer_id"])
        self.assertTrue(accepted["ok"])
        self.assertNotIn("health_potion", get_inventory(101))
        self.assertIn("health_potion", get_inventory(102))
        self.assertEqual(accept_trade(102, offer["offer_id"])["error"], "offer_unavailable")

    def test_equipped_item_cannot_be_listed_for_trade(self):
        result = create_trade_offer(101, "iron_sword")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "item_equipped")


if __name__ == "__main__":
    unittest.main()
