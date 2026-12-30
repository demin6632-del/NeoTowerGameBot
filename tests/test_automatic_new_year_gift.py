import unittest
from unittest.mock import AsyncMock, patch

from winter_notifications import _deliver_event, FIREWORKS_MESSAGE_EFFECT_ID


class AutomaticNewYearGiftTests(unittest.IsolatedAsyncioTestCase):
    async def test_midnight_notice_grants_shared_one_time_gift(self):
        bot = type("Bot", (), {"send_message": AsyncMock()})()
        with patch("winter_notifications._player_ids", return_value=[123]), \
             patch("winter_notifications._was_sent", return_value=False), \
             patch("winter_notifications._mark_sent") as mark_sent, \
             patch("winter_notifications.grant_reward_once", return_value=True) as grant:
            await _deliver_event(bot, "new_year_midnight", "С Новым годом!")

        grant.assert_called_once_with(
            123, "new_year_midnight_claimed", 120, 100,
            item="snowflake_shard", item_quantity=5
        )
        bot.send_message.assert_awaited_once_with(123, "С Новым годом!", message_effect_id=FIREWORKS_MESSAGE_EFFECT_ID)
        mark_sent.assert_called_once_with("new_year_midnight", 123)

    async def test_non_midnight_notice_does_not_grant_new_year_gift(self):
        bot = type("Bot", (), {"send_message": AsyncMock()})()
        with patch("winter_notifications._player_ids", return_value=[123]), \
             patch("winter_notifications._was_sent", return_value=False), \
             patch("winter_notifications._mark_sent"), \
             patch("winter_notifications.grant_reward_once") as grant:
            await _deliver_event(bot, "new_year_countdown", "Через десять минут!")

        grant.assert_not_called()
        bot.send_message.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
