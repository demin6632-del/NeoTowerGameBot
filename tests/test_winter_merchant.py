import unittest
from unittest.mock import patch

from winter_merchant import WINTER_MERCHANT_ITEMS, serialize_winter_merchant
from world_service import perform_world_action


class WinterMerchantCatalogTests(unittest.TestCase):
    def test_catalog_has_three_unique_equipment_items_and_potion(self):
        ids = [entry["id"] for entry in WINTER_MERCHANT_ITEMS]
        self.assertEqual(ids, ["winter_sabre", "winter_guard_armor", "blizzard_ring", "health_potion"])
        self.assertEqual(len(ids), len(set(ids)))

    def test_catalog_reports_shards_and_owned_items(self):
        state = serialize_winter_merchant([
            "snowflake_shard", "snowflake_shard", "winter_sabre", "health_potion"
        ])
        self.assertEqual(state["shards"], 2)
        by_id = {item["id"]: item for item in state["items"]}
        self.assertEqual(by_id["winter_sabre"]["owned"], 1)
        self.assertEqual(by_id["health_potion"]["owned"], 1)


class WinterMerchantActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_trade_is_only_available_at_awakened_sanctuary(self):
        progress = {"scene": 0, "flags": ["world_pos_1_-2", "winter_sanctuary_done"], "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ):
            result = await perform_world_action(99101, "winter_trade", choice="winter_sabre")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_merchant_unavailable")

    async def test_trade_requires_awakened_sanctuary(self):
        progress = {"scene": 0, "flags": ["world_pos_0_-2"], "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ):
            result = await perform_world_action(99102, "winter_trade", choice="winter_sabre")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_merchant_unavailable")

    async def test_successful_trade_uses_server_price_and_returns_balance(self):
        progress = {"scene": 0, "flags": ["world_pos_0_-2", "winter_sanctuary_done"], "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.exchange_winter_shards",
                 return_value={"ok": True, "remaining_shards": 3}) as exchange:
            result = await perform_world_action(99103, "winter_trade", choice="winter_sabre")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "winter_trade_completed")
        self.assertEqual(result["remaining_shards"], 3)
        exchange.assert_called_once_with(99103, "winter_sabre", 12)

    async def test_trade_rejects_insufficient_shards(self):
        progress = {"scene": 0, "flags": ["world_pos_0_-2", "winter_sanctuary_done"], "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.exchange_winter_shards",
                 return_value="insufficient_snowflake_shards"):
            result = await perform_world_action(99104, "winter_trade", choice="winter_sabre")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "insufficient_snowflake_shards")

    async def test_trade_can_finish_on_completion_grace_day(self):
        progress = {"scene": 0, "flags": ["world_pos_0_-2", "winter_sanctuary_done"], "completed": False}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.exchange_winter_shards",
            return_value={"ok": True, "remaining_shards": 0}
        ):
            result = await perform_world_action(99105, "winter_trade", choice="health_potion")
        self.assertTrue(result["ok"])
        self.assertEqual(result["item"], "health_potion")


if __name__ == "__main__":
    unittest.main()
