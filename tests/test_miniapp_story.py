import hashlib
import hmac
import json
import time
import unittest
from urllib.parse import urlencode
from unittest.mock import patch, AsyncMock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from miniapp import register_miniapp_routes, serialize_story


BOT_TOKEN = "123456:TEST_TOKEN_FOR_UNIT_TESTS_ONLY"


def make_init_data():
    values = {
        "auth_date": str(int(time.time())),
        "query_id": "AAE-story-test",
        "user": json.dumps({"id": 42, "first_name": "Test"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


PLAYER = {
    "name": "Carodey", "hero": "cyborg", "hp": 240, "damage": 50,
    "armor": 40, "level": 3, "xp": 1175, "floor": 7,
    "credits": 3350, "tower_cleared": 0,
}


class StorySerializationTests(unittest.TestCase):
    def test_existing_chapter_text_and_choice_ids_are_exposed(self):
        story = serialize_story(0, [], False)
        self.assertIn("Эйдрас", story["text"])
        self.assertEqual({choice["id"] for choice in story["choices"]}, {"forest", "road"})
        self.assertEqual(story["scene"], 0)


class MiniAppStoryApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = web.Application()
        register_miniapp_routes(app, BOT_TOKEN)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.headers = {"Authorization": "tma " + make_init_data()}

    async def asyncTearDown(self):
        await self.client.close()

    async def test_story_route_returns_current_saved_scene(self):
        with patch("miniapp.get_player", return_value=PLAYER), patch(
            "miniapp.get_story_progress",
            return_value={"scene": 2, "flags": ["help", "forest"], "completed": False},
        ):
            response = await self.client.get("/api/v1/story", headers=self.headers)
            payload = await response.json()

        self.assertEqual(response.status, 200)
        self.assertEqual(payload["data"]["scene"], 2)
        self.assertIn("Элиан рассказывает", payload["data"]["text"])

    async def test_story_choice_uses_shared_service_and_returns_updated_state(self):
        choice_result = {
            "ok": True, "scene": 1, "flags": ["forest"],
            "completed": False, "battle": False,
        }
        with patch("miniapp.get_player", return_value=PLAYER), patch(
            "miniapp.choose_story", new=AsyncMock(return_value=choice_result)
        ) as choose:
            response = await self.client.post(
                "/api/v1/story/choice",
                headers=self.headers,
                json={"choice": "forest"},
            )
            payload = await response.json()

        choose.assert_awaited_once_with(42, "forest")
        self.assertEqual(response.status, 200)
        self.assertEqual(payload["data"]["story"]["scene"], 1)
        self.assertIn("королевских хранителей", payload["data"]["story"]["text"])

    async def test_client_cannot_inject_scene_or_reward(self):
        with patch("miniapp.get_player", return_value=PLAYER), patch(
            "miniapp.choose_story", new=AsyncMock()
        ) as choose:
            response = await self.client.post(
                "/api/v1/story/choice",
                headers=self.headers,
                json={"choice": "forest", "scene": 3, "credits": 999999},
            )
            payload = await response.json()

        self.assertEqual(response.status, 400)
        self.assertEqual(payload["error"]["code"], "invalid_story_choice")
        choose.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
