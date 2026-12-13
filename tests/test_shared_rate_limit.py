import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import database


class SharedRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "rate-limit-test.sqlite")
        self.database_path_patch = patch.object(database, "DATABASE", self.db_path)
        self.database_url_patch = patch.object(database, "DATABASE_URL", None)
        self.database_path_patch.start()
        self.database_url_patch.start()
        db = database.connect()
        try:
            db.execute("""
                CREATE TABLE shared_rate_limit_buckets(
                    identity TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    window_started_at INTEGER NOT NULL,
                    request_count INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    PRIMARY KEY(identity, scope)
                )
            """)
            db.commit()
        finally:
            db.close()

    def tearDown(self):
        self.database_url_patch.stop()
        self.database_path_patch.stop()
        self.temp_dir.cleanup()

    def test_enforces_limit_and_returns_retry_after(self):
        results = [
            database.consume_shared_rate_limit("user:1", "GET:60:120", 60, 3, now=1000)
            for _ in range(4)
        ]
        self.assertEqual([item["allowed"] for item in results], [True, True, True, False])
        self.assertEqual(results[-1]["retry_after"], 60)

    def test_starts_a_new_window_after_expiry(self):
        first = database.consume_shared_rate_limit("user:2", "POST:60:2", 60, 2, now=1000)
        second = database.consume_shared_rate_limit("user:2", "POST:60:2", 60, 2, now=1001)
        next_window = database.consume_shared_rate_limit("user:2", "POST:60:2", 60, 2, now=1060)
        self.assertTrue(first["allowed"])
        self.assertTrue(second["allowed"])
        self.assertTrue(next_window["allowed"])
        self.assertEqual(next_window["retry_after"], 60)

    def test_concurrent_requests_cannot_exceed_limit(self):
        def consume(_):
            return database.consume_shared_rate_limit(
                "user:3", "POST:60:5", 60, 5, now=2000
            )["allowed"]

        with ThreadPoolExecutor(max_workers=12) as executor:
            outcomes = list(executor.map(consume, range(24)))
        self.assertEqual(sum(outcomes), 5)


if __name__ == "__main__":
    unittest.main()


class SharedRateLimitFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_failure_uses_local_limiter_and_calls_handler_once(self):
        from types import SimpleNamespace
        import miniapp

        miniapp._RATE_LIMIT_BUCKETS.clear()
        request = SimpleNamespace(
            path="/api/v1/test",
            method="GET",
            headers={},
            remote="127.0.0.9",
            app={},
        )
        calls = []

        async def handler(_request):
            calls.append("called")
            return "ok"

        with patch.object(miniapp, "SHARED_RATE_LIMITER_ENABLED", True), \
             patch.object(miniapp, "consume_shared_rate_limit", side_effect=RuntimeError("database unavailable")), \
             patch.object(miniapp.logger, "exception"):
            result = await miniapp.miniapp_rate_limit_middleware(request, handler)

        self.assertEqual(result, "ok")
        self.assertEqual(calls, ["called"])
        miniapp._RATE_LIMIT_BUCKETS.clear()


class SharedRateLimitMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_limit_returns_429_and_retry_after(self):
        from types import SimpleNamespace
        import miniapp

        request = SimpleNamespace(
            path="/api/v1/test",
            method="GET",
            headers={},
            remote="127.0.0.10",
            app={},
        )
        calls = []

        async def handler(_request):
            calls.append("called")
            return "ok"

        with patch.object(miniapp, "SHARED_RATE_LIMITER_ENABLED", True), \\
             patch.object(
                 miniapp,
                 "consume_shared_rate_limit",
                 return_value={"allowed": False, "retry_after": 37},
             ):
            response = await miniapp.miniapp_rate_limit_middleware(request, handler)

        self.assertEqual(response.status, 429)
        self.assertEqual(response.headers.get("Retry-After"), "37")
        self.assertEqual(calls, [])
