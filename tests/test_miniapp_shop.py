import hashlib
import hmac
import json
import time
import unittest
from urllib.parse import urlencode
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from miniapp import register_miniapp_routes
from shop_catalog import SHOP_PRICES, serialize_shop_catalog


BOT_TOKEN = "123456:TEST_TOKEN_FOR_UNIT_TESTS_ONLY"


def make_init_data():
    values = {
        "auth_date": str(int(time.time())),
        "query_id": "AAE-shop-test",
        "user": json.dumps({"id": 42, "first_name": "Test"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


class ShopCatalogTests(unittest.TestCase):
    def test_catalog_uses_existing_server_prices_and_owned_counts(self):
        catalog = serialize_shop_catalog(["iron_sword", "steel_armor", "health_potion", "health_potion"])
        armor = next(item for item in catalog if item["id"] == "steel_armor")
        potion = next(item for item in catalog if item["id"] == "health_potion")
        self.assertEqual(armor["price"], SHOP_PRICES["steel_armor"])
        self.assertEqual(armor["sell_price"], 250)
        self.assertEqual(armor["owned"], 1)
        self.assertEqual(potion["owned"], 2)


class MiniAppShopApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = web.Application()
        register_miniapp_routes(app, BOT_TOKEN)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.headers = {"Authorization": "tma " + make_init_data()}

    async def asyncTearDown(self):
        await self.client.close()

    async def test_shop_catalog_requires_authenticated_existing_player(self):
        player = {
            "name": "Carodey", "hero": "cyborg", "hp": 240, "damage": 50,
            "armor": 40, "level": 3, "xp": 1175, "floor": 7,
            "credits": 3350, "tower_cleared": 0,
        }
        with patch("miniapp.get_player", return_value=player), patch(
            "miniapp.get_inventory", return_value=["iron_sword", "health_potion"]
        ):
            response = await self.client.get("/api/v1/shop", headers=self.headers)
            payload = await response.json()

        self.assertEqual(response.status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["credits"], 3350)
        potion = next(item for item in payload["data"]["catalog"] if item["id"] == "health_potion")
        self.assertEqual(potion["owned"], 1)

    async def test_buy_uses_server_price_and_returns_updated_player(self):
        original = {
            "name": "Carodey", "hero": "cyborg", "hp": 240, "damage": 50,
            "armor": 40, "level": 3, "xp": 1175, "floor": 7,
            "credits": 3350, "tower_cleared": 0,
        }
        updated = dict(original, credits=2850)
        with patch("miniapp.get_player", side_effect=[original, updated]), patch(
            "miniapp.get_inventory", side_effect=[["iron_sword"], ["iron_sword", "steel_armor"]]
        ), patch("miniapp.get_equipment", return_value="iron_sword"), patch(
            "miniapp.get_story_progress", return_value={"scene": 0, "flags": [], "completed": False}
        ), patch("miniapp.buy_item", return_value=True) as buy:
            response = await self.client.post(
                "/api/v1/shop/action",
                headers=self.headers,
                json={"action": "buy", "item": "steel_armor"},
            )
            payload = await response.json()

        buy.assert_called_once_with(42, "steel_armor", 500)
        self.assertEqual(response.status, 200)
        self.assertEqual(payload["data"]["player"]["credits"], 2850)
        self.assertEqual(payload["data"]["catalog"][0]["owned"], 1)

    async def test_client_cannot_supply_price_or_unknown_item(self):
        with patch("miniapp.get_player", return_value={
            "name": "Carodey", "hero": "cyborg", "hp": 240, "damage": 50,
            "armor": 40, "level": 3, "xp": 1175, "floor": 7,
            "credits": 3350, "tower_cleared": 0,
        }), patch("miniapp.buy_item") as buy:
            response = await self.client.post(
                "/api/v1/shop/action",
                headers=self.headers,
                json={"action": "buy", "item": "steel_armor", "price": 1},
            )
            payload = await response.json()

        self.assertEqual(response.status, 400)
        self.assertEqual(payload["error"]["code"], "invalid_shop_action")
        buy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
