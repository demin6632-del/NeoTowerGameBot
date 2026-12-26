import hashlib
import os
import hmac
import json
import time
import unittest
from unittest.mock import AsyncMock
from urllib.parse import urlencode

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from miniapp import InitDataError, _is_creator_account, configure_telegram_menu_button, register_miniapp_routes, serialize_inventory, serialize_player, validate_init_data


BOT_TOKEN = "123456:TEST_TOKEN_FOR_UNIT_TESTS_ONLY"


def make_init_data(user_id=42, auth_date=None, bot_token=BOT_TOKEN, extra=None):
    values = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "query_id": "AAE-test-query",
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    values.update(extra or {})
    data_check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


class MiniAppAuthTests(unittest.TestCase):
    def test_valid_init_data_returns_authenticated_telegram_user(self):
        user = validate_init_data(make_init_data(), BOT_TOKEN)
        self.assertEqual(user["id"], 42)
        self.assertEqual(user["first_name"], "Test")

    def test_modified_payload_is_rejected(self):
        payload = make_init_data().replace("AAE-test-query", "AAE-forged-query")
        with self.assertRaises(InitDataError):
            validate_init_data(payload, BOT_TOKEN)

    def test_expired_init_data_is_rejected(self):
        payload = make_init_data(auth_date=int(time.time()) - 601)
        with self.assertRaises(InitDataError):
            validate_init_data(payload, BOT_TOKEN)

    def test_future_auth_date_is_rejected(self):
        payload = make_init_data(auth_date=int(time.time()) + 61)
        with self.assertRaises(InitDataError):
            validate_init_data(payload, BOT_TOKEN)

    def test_duplicate_fields_are_rejected(self):
        payload = make_init_data() + "&auth_date=1"
        with self.assertRaises(InitDataError):
            validate_init_data(payload, BOT_TOKEN)

    def test_non_numeric_or_boolean_user_id_is_rejected(self):
        payload = make_init_data(user_id=True)
        with self.assertRaises(InitDataError):
            validate_init_data(payload, BOT_TOKEN)

    def test_missing_hash_is_rejected(self):
        payload = make_init_data().split("&hash=", 1)[0]
        with self.assertRaises(InitDataError):
            validate_init_data(payload, BOT_TOKEN)


class MiniAppSerializationTests(unittest.TestCase):
    def test_inventory_serializer_returns_only_known_items_and_equipped_state(self):
        items = serialize_inventory(
            ["iron_sword", "health_potion", "health_potion", "unknown_item"],
            "iron_sword",
        )
        self.assertEqual(len(items), 2)
        potion = next(item for item in items if item["id"] == "health_potion")
        sword = next(item for item in items if item["id"] == "iron_sword")
        self.assertEqual(potion["quantity"], 2)
        self.assertFalse(potion["equipped"])
        self.assertTrue(sword["equipped"])

    def test_player_serializer_does_not_invent_max_hp(self):
        player = {
            "name": "Carodey", "hero": "cyborg", "hp": 240, "damage": 50,
            "armor": 40, "level": 3, "xp": 1175, "floor": 7,
            "credits": 3350, "tower_cleared": 0,
        }
        data = serialize_player(player)
        self.assertEqual(data["hp"], 240)
        self.assertNotIn("max_hp", data)


class MiniAppMenuButtonTests(unittest.IsolatedAsyncioTestCase):
    async def test_menu_button_opens_authenticated_mini_app(self):
        bot = type("FakeBot", (), {"set_chat_menu_button": AsyncMock()})()
        await configure_telegram_menu_button(bot, "https://example.test/")
        bot.set_chat_menu_button.assert_awaited_once()
        menu = bot.set_chat_menu_button.await_args.kwargs["menu_button"]
        self.assertEqual(menu.text, "NEXUS")
        self.assertEqual(menu.web_app.url, "https://example.test/app")


class CreatorPromoAccessTests(unittest.TestCase):
    def test_creator_identity_matches_bot_configuration(self):
        with unittest.mock.patch.dict(os.environ, {"CREATOR_TELEGRAM_ID": "777"}, clear=True):
            self.assertTrue(_is_creator_account(777))
            self.assertFalse(_is_creator_account(778))

    def test_feedback_admin_is_the_fallback_creator_identity(self):
        with unittest.mock.patch.dict(os.environ, {"FEEDBACK_ADMIN_ID": "888"}, clear=True):
            self.assertTrue(_is_creator_account(888))
            self.assertFalse(_is_creator_account(777))


class MiniAppRouteTests(unittest.TestCase):
    def test_world_equipment_and_battle_actions_are_registered(self):
        app = web.Application()
        register_miniapp_routes(app, BOT_TOKEN)
        routes = {(route.method, route.resource.canonical) for route in app.router.routes()}
        self.assertIn(("POST", "/api/v1/world/move"), routes)
        self.assertIn(("POST", "/api/v1/world/action"), routes)
        self.assertIn(("POST", "/api/v1/equipment"), routes)
        self.assertIn(("POST", "/api/v1/battle/action"), routes)
        self.assertIn(("POST", "/api/v1/expedition/action"), routes)
        self.assertIn(("POST", "/api/v1/world-boss/action"), routes)
        self.assertIn(("GET", "/api/v1/shop"), routes)
        self.assertIn(("POST", "/api/v1/shop/action"), routes)
        self.assertIn(("GET", "/api/v1/story"), routes)
        self.assertIn(("POST", "/api/v1/story/choice"), routes)
        self.assertIn(("POST", "/api/v1/promo/redeem"), routes)
        self.assertIn(("GET", "/api/v1/promo/admin"), routes)
        self.assertIn(("POST", "/api/v1/promo/admin"), routes)


class MiniAppPlayerActivityTests(unittest.IsolatedAsyncioTestCase):
    async def test_authenticated_miniapp_api_request_records_player_activity(self):
        from unittest.mock import patch

        self.app = web.Application()
        register_miniapp_routes(self.app, BOT_TOKEN)
        client = TestClient(TestServer(self.app))
        await client.start_server()
        try:
            with patch("miniapp.get_player", return_value={"id": 4242, "name": "Test", "hero": "warrior", "hp": 100, "current_hp": 100, "damage": 10, "armor": 5, "level": 1, "xp": 0, "floor": 1, "credits": 0, "tower_cleared": 0}), patch(
                "miniapp.record_player_activity"
            ) as record_activity:
                response = await client.get(
                    "/api/v1/me",
                    headers={"Authorization": "tma " + make_init_data(user_id=4242)},
                )
                self.assertEqual(response.status, 200)
                record_activity.assert_called_once_with(4242, "miniapp")
        finally:
            await client.close()

    async def test_activity_tracking_failure_does_not_break_miniapp(self):
        from unittest.mock import patch

        self.app = web.Application()
        register_miniapp_routes(self.app, BOT_TOKEN)
        client = TestClient(TestServer(self.app))
        await client.start_server()
        try:
            with patch("miniapp.get_player", return_value={"id": 4242, "name": "Test", "hero": "warrior", "hp": 100, "current_hp": 100, "damage": 10, "armor": 5, "level": 1, "xp": 0, "floor": 1, "credits": 0, "tower_cleared": 0}), patch(
                "miniapp.record_player_activity", side_effect=RuntimeError("database unavailable")
            ):
                response = await client.get(
                    "/api/v1/me",
                    headers={"Authorization": "tma " + make_init_data(user_id=4242)},
                )
                self.assertEqual(response.status, 200)
        finally:
            await client.close()


class PromoAdminAccessRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = web.Application()
        register_miniapp_routes(self.app, BOT_TOKEN)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_non_creator_cannot_list_promo_codes(self):
        from unittest.mock import patch

        auth = AsyncMock(return_value=(({"id": 4242}, {}), None))
        with patch("miniapp._authenticated_player", auth), patch(
            "miniapp._is_creator_account", return_value=False
        ), patch("miniapp.list_promo_codes") as list_codes:
            response = await self.client.get("/api/v1/promo/admin")
            self.assertEqual(response.status, 403)
            self.assertEqual((await response.json())["error"]["code"], "creator_only")
            list_codes.assert_not_called()

    async def test_non_creator_cannot_create_or_delete_promo_codes(self):
        from unittest.mock import patch

        auth = AsyncMock(return_value=(({"id": 4242}, {}), None))
        with patch("miniapp._authenticated_player", auth), patch(
            "miniapp._is_creator_account", return_value=False
        ), patch("miniapp.create_promo_code") as create_code, patch(
            "miniapp.delete_promo_code"
        ) as delete_code:
            create_response = await self.client.post(
                "/api/v1/promo/admin",
                json={"action": "create", "code": "FORBIDDEN", "credits": 100,
                      "xp": 50, "max_uses": 10, "days": 7},
            )
            delete_response = await self.client.post(
                "/api/v1/promo/admin",
                json={"action": "delete", "code": "ABYSS100"},
            )
            self.assertEqual(create_response.status, 403)
            self.assertEqual(delete_response.status, 403)
            self.assertEqual((await create_response.json())["error"]["code"], "creator_only")
            self.assertEqual((await delete_response.json())["error"]["code"], "creator_only")
            create_code.assert_not_called()
            delete_code.assert_not_called()


class BattleActionIdempotencyRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = web.Application()
        register_miniapp_routes(self.app, BOT_TOKEN)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_battle_action_requires_and_forwards_request_id(self):
        from unittest.mock import patch

        auth = AsyncMock(return_value=(({ "id": 4242 }, {}), None))
        result = {
            "ok": True, "outcome": "active", "state": None,
            "awarded": False, "reward": 0, "xp_reward": 0,
        }
        with patch("miniapp._authenticated_player", auth), patch(
            "miniapp.execute_battle_action", AsyncMock(return_value=result)
        ) as execute:
            missing = await self.client.post(
                "/api/v1/battle/action", json={"action": "attack"}
            )
            self.assertEqual(missing.status, 400)
            execute.assert_not_awaited()

            response = await self.client.post(
                "/api/v1/battle/action",
                json={"action": "attack", "request_id": "miniapp-retry-0001"},
            )
            self.assertEqual(response.status, 200)
            execute.assert_awaited_once_with(
                4242, "attack", request_id="miniapp-retry-0001"
            )


class GuildActionRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = web.Application()
        register_miniapp_routes(self.app, BOT_TOKEN)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_contribution_action_reaches_service_and_returns_updated_guild(self):
        from unittest.mock import patch

        auth = AsyncMock(return_value=(({"id": 42}, {}), None))
        overview = {"guild": {"level": 2, "treasury": 50}}
        with patch("miniapp._authenticated_player", auth), patch(
            "miniapp.contribute_to_guild",
            return_value={
                "ok": True, "contributed": 50, "level": 2,
                "guild_xp": 0, "treasury": 50, "leveled_up": True,
            },
        ) as contribute, patch("miniapp.guild_overview", return_value=overview):
            response = await self.client.post(
                "/api/v1/guild/action",
                json={"action": "contribute", "amount": 50},
            )
            self.assertEqual(response.status, 200)
            self.assertEqual((await response.json())["data"], overview)
            contribute.assert_called_once_with(42, 50)

    async def test_contribution_rejects_boolean_amount_and_preserves_credit_error(self):
        from unittest.mock import patch

        auth = AsyncMock(return_value=(({"id": 42}, {}), None))
        with patch("miniapp._authenticated_player", auth), patch(
            "miniapp.contribute_to_guild",
            return_value={"ok": False, "error": "insufficient_credits"},
        ) as contribute:
            invalid = await self.client.post(
                "/api/v1/guild/action",
                json={"action": "contribute", "amount": True},
            )
            self.assertEqual(invalid.status, 400)
            contribute.assert_not_called()

            insufficient = await self.client.post(
                "/api/v1/guild/action",
                json={"action": "contribute", "amount": 250},
            )
            self.assertEqual(insufficient.status, 409)
            self.assertEqual((await insufficient.json())["error"]["code"], "insufficient_credits")
            contribute.assert_called_once_with(42, 250)


if __name__ == "__main__":
    unittest.main()
