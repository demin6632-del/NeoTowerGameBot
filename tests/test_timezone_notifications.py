import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from timezone_preferences import valid_timezone, timezone_picker_keyboard
from world import tile_keyboard
from winter_notifications import _deliver_player_schedule, _deliver_timezone_setup_prompts, _events_for_date


class PlayerTimezoneTests(unittest.TestCase):
    def test_iana_timezones_are_validated(self):
        self.assertTrue(valid_timezone("Europe/Moscow"))
        self.assertTrue(valid_timezone("Asia/Vladivostok"))
        self.assertFalse(valid_timezone("Russia/Moscow"))
        self.assertFalse(valid_timezone("Not/A_Timezone"))

    def test_timezone_picker_has_region_groups(self):
        keyboard = timezone_picker_keyboard()
        callback_data = [
            button.callback_data
            for row in keyboard.inline_keyboard
            for button in row
        ]
        self.assertIn("timezone:group:russia", callback_data)
        self.assertIn("timezone:group:americas", callback_data)
        self.assertIn("timezone:manual", callback_data)

    def test_telegram_new_year_button_uses_selected_player_timezone(self):
        with patch("new_year_event.new_year_event_active", return_value=True) as active:
            keyboard = tile_keyboard(0, -2, [], timezone_name="Europe/Moscow")
        active.assert_called_once_with(timezone_name="Europe/Moscow")
        callback_data = [
            button.callback_data
            for row in keyboard.inline_keyboard
            for button in row
        ]
        self.assertIn("world:new_year_scene", callback_data)


class LocalNotificationScheduleTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_year_midnight_uses_players_timezone(self):
        bot = object()
        now = datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc)  # 00:00 in Moscow
        with patch("winter_notifications._player_ids", return_value=[42]), \
             patch("winter_notifications.get_player_timezone", return_value="Europe/Moscow"), \
             patch("winter_notifications.grant_reward_once", return_value=True), \
             patch("winter_notifications._deliver_to_user", new_callable=AsyncMock) as deliver:
            await _deliver_player_schedule(bot, now)

        deliver.assert_awaited_once()
        args = deliver.await_args.args
        self.assertEqual(args[1], "new_year_midnight")
        self.assertEqual(args[3], 42)

    async def test_daily_chapter_notice_is_sent_at_nine_local(self):
        bot = object()
        now = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)  # 09:00 in Moscow
        with patch("winter_notifications._player_ids", return_value=[42]), \
             patch("winter_notifications.get_player_timezone", return_value="Europe/Moscow"), \
             patch("winter_notifications.grant_reward_once", return_value=True), \
             patch("winter_notifications._deliver_to_user", new_callable=AsyncMock) as deliver:
            await _deliver_player_schedule(bot, now)

        deliver.assert_awaited_once()
        self.assertEqual(deliver.await_args.args[1], "winter_chapter_01")

    async def test_future_local_date_waits_until_campaign_date_opens_utc(self):
        bot = object()
        before_unlock = datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc)  # 09:00 Jan 1 in Vladivostok
        with patch("winter_notifications._player_ids", return_value=[42]), \
             patch("winter_notifications.get_player_timezone", return_value="Asia/Vladivostok"), \
             patch("winter_notifications.grant_reward_once", return_value=True), \
             patch("winter_notifications._deliver_to_user", new_callable=AsyncMock) as deliver:
            await _deliver_player_schedule(bot, before_unlock)
        deliver.assert_not_awaited()

        after_unlock = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
        with patch("winter_notifications._player_ids", return_value=[42]), \
             patch("winter_notifications.get_player_timezone", return_value="Asia/Vladivostok"), \
             patch("winter_notifications.grant_reward_once", return_value=True), \
             patch("winter_notifications._deliver_to_user", new_callable=AsyncMock) as deliver:
            await _deliver_player_schedule(bot, after_unlock)
        deliver.assert_awaited_once()
        self.assertEqual(deliver.await_args.args[1], "winter_chapter_01")

    async def test_existing_player_without_timezone_keeps_legacy_helsinki_new_year(self):
        bot = object()
        now = datetime(2026, 12, 31, 22, 0, tzinfo=timezone.utc)  # 00:00 in Helsinki
        with patch("winter_notifications._player_ids", return_value=[42]), \
             patch("winter_notifications.get_player_timezone", return_value=None), \
             patch("winter_notifications.grant_reward_once", return_value=True), \
             patch("winter_notifications._deliver_to_user", new_callable=AsyncMock) as deliver:
            await _deliver_player_schedule(bot, now)
        deliver.assert_awaited_once()
        self.assertEqual(deliver.await_args.args[1], "new_year_midnight")

    async def test_calendar_notices_use_real_line_breaks(self):
        for event_key, message in _events_for_date(datetime(2027, 1, 15).date()):
            self.assertNotIn("\\n", message)
            self.assertIn("\n\n", message)

    async def test_all_players_are_scheduled_in_same_poll(self):
        bot = object()
        player_ids = [41, 42, 43]
        with patch("winter_notifications._player_ids", return_value=player_ids), \
             patch("winter_notifications.get_player_timezone", return_value="Europe/Moscow"), \
             patch("winter_notifications.grant_reward_once", return_value=True), \
             patch("winter_notifications._deliver_to_user", new_callable=AsyncMock) as deliver:
            await _deliver_player_schedule(bot, datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc))
        self.assertEqual(deliver.await_count, 3)
        self.assertEqual({call.args[3] for call in deliver.await_args_list}, set(player_ids))

    async def test_new_year_gift_is_recovered_after_midnight_window(self):
        bot = object()
        now = datetime(2027, 1, 1, 22, 0, tzinfo=timezone.utc)  # 01:00 Jan 2 in Moscow? no
        now = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)  # 03:00 Jan 1 in Moscow
        with patch("winter_notifications._player_ids", return_value=[42]), \
             patch("winter_notifications.get_player_timezone", return_value="Europe/Moscow"), \
             patch("winter_notifications.grant_reward_once", return_value=True) as grant, \
             patch("winter_notifications._deliver_to_user", new_callable=AsyncMock) as deliver:
            await _deliver_player_schedule(bot, now)
        grant.assert_called_once_with(42, "new_year_midnight_claimed", 120, 100, item="snowflake_shard", item_quantity=5)
        deliver.assert_not_awaited()

    async def test_existing_players_receive_timezone_setup_prompt_once(self):
        bot = type("Bot", (), {"send_message": AsyncMock()})()
        with patch("winter_notifications._player_ids", return_value=[42]), \
             patch("winter_notifications.get_player_timezone", return_value=None), \
             patch("winter_notifications.timezone_prompt_was_sent", return_value=False), \
             patch("winter_notifications.mark_timezone_prompt_sent") as mark:
            await _deliver_timezone_setup_prompts(bot)
        bot.send_message.assert_awaited_once()
        mark.assert_called_once_with(42)


if __name__ == "__main__":
    unittest.main()
