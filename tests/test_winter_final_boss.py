import unittest
from unittest.mock import AsyncMock, patch

from world_service import perform_world_action
from winter_campaign import WINTER_CHAPTERS
from combat_service import _execute_battle_action_once


class WinterFinalBossUnlockTests(unittest.IsolatedAsyncioTestCase):
    async def test_boss_starts_only_after_thirteenth_chapter_on_day_fourteen(self):
        user_id = 981001
        flags = [
            "world_pos_1_-8", "winter_sanctuary_done", "winter_quest_done",
            "winter_campaign_done_13", "winter_campaign_started_14", "world_found_1_-8",
        ]
        progress = {"scene": 0, "flags": flags, "completed": False}
        started_state = {"enemy": {"name": "Сердце зимы — Первородный холод"}}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.campaign_day", return_value=14
        ), patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save_progress, patch(
            "combat_service.start_world_encounter",
            new=AsyncMock(return_value={"ok": True, "state": started_state}),
        ) as start_boss:
            result = await perform_world_action(user_id, "winter_boss")

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "world_battle")
        self.assertTrue(result["winter_boss"])
        save_progress.assert_called_once()
        saved_flags = save_progress.call_args.args[2]
        self.assertIn("winter_final_boss_pending", saved_flags)
        config = start_boss.await_args.kwargs["enemy_config"]
        self.assertTrue(config["boss"])
        self.assertEqual(config["extra_flags"], ["winter_final_boss_done"])
        self.assertEqual(config["extra_items"]["winter_heart"], 1)

    async def test_boss_is_locked_before_fourteenth_day(self):
        progress = {"scene": 0, "flags": [
            "world_pos_1_-8", "winter_quest_done", "winter_campaign_done_13",
            "winter_campaign_started_14", "world_found_1_-8",
        ], "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.campaign_day", return_value=13
        ), patch("world_service.get_story_progress", return_value=progress), patch(
            "combat_service.start_world_encounter", new=AsyncMock()
        ) as start_boss:
            result = await perform_world_action(981002, "winter_boss")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_boss_locked")
        start_boss.assert_not_awaited()

    async def test_fourteenth_chapter_reward_requires_boss_victory(self):
        flags = [
            "world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
            "winter_campaign_started_14", "world_found_1_-8",
        ] + [f"winter_campaign_done_{day}" for day in range(1, 14)]
        progress = {"scene": 0, "flags": flags, "completed": False}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.next_campaign_chapter", return_value=WINTER_CHAPTERS[-1]), patch(
            "world_service.grant_reward_once"
        ) as grant:
            result = await perform_world_action(981003, "winter_chapter")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_final_boss_required")
        grant.assert_not_called()


    async def test_final_chapter_reward_can_be_claimed_on_grace_day_after_boss_victory(self):
        flags = [
            "world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
            "world_found_1_-8", "winter_campaign_started_14", "winter_final_boss_done",
        ] + [f"winter_campaign_done_{day}" for day in range(1, 14)]
        progress = {"scene": 0, "flags": flags, "completed": False}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.next_campaign_chapter", return_value=WINTER_CHAPTERS[-1]
        ), patch("world_service.grant_reward_once", return_value=True) as grant:
            result = await perform_world_action(981006, "winter_chapter")
        self.assertTrue(result["ok"])
        self.assertEqual(result["chapter"], 14)
        self.assertEqual(grant.call_args.args[1], "winter_campaign_done_14")

    async def test_new_final_boss_cannot_be_started_on_grace_day(self):
        progress = {"scene": 0, "flags": [
            "world_pos_1_-8", "winter_quest_done", "winter_campaign_done_13",
            "world_found_1_-8",
        ], "completed": False}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.campaign_day", return_value=14), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("combat_service.start_world_encounter", new=AsyncMock()) as start_boss:
            result = await perform_world_action(981007, "winter_boss")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_event_inactive")
        start_boss.assert_not_awaited()


    async def test_started_final_boss_can_be_finished_on_grace_day(self):
        progress = {"scene": 0, "flags": [
            "world_pos_1_-8", "winter_quest_done", "winter_campaign_done_13",
            "winter_campaign_started_14", "world_found_1_-8",
        ], "completed": False}
        started_state = {"enemy": {"name": "Сердце зимы — Первородный холод"}}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.campaign_day", return_value=14), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.set_story_progress"), patch(
            "combat_service.start_world_encounter",
            new=AsyncMock(return_value={"ok": True, "state": started_state}),
        ) as start_boss:
            result = await perform_world_action(981008, "winter_boss")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "world_battle")
        start_boss.assert_awaited_once()


class WinterFinalBossCombatTests(unittest.IsolatedAsyncioTestCase):
    def _boss_state(self):
        return {
            "battle_id": "winter-test-battle",
            "mode": "world",
            "world_encounter": {
                "pending_flag": "winter_final_boss_pending",
                "reward_flag": "winter_final_boss_reward",
                "xp_reward": 220,
                "credit_reward": 180,
                "loot_tier": "rare",
                "extra_items": {"snowflake_shard": 5, "winter_heart": 1},
                "extra_flags": ["winter_final_boss_done"],
                "is_winter_boss": True,
            },
            "enemy": {"name": "Сердце зимы", "hp": 300, "damage": 12, "enemy_armor": 7},
            "enemy_hp": 0,
            "player_hp": 64,
            "log": [],
            "skill_cooldown": 0,
            "enemy_turns": 2,
        }

    async def test_victory_grants_unique_artifact_and_completion_flag_once(self):
        user_id = 981004
        player = {"id": user_id, "hp": 120, "current_hp": 64, "damage": 12,
                  "armor": 6, "floor": 1, "tower_cleared": 0, "equipment": ""}
        state = self._boss_state()
        with patch("combat_service.get_player", return_value=player), patch(
            "combat_service.get_battle_session", return_value=state
        ), patch("combat_service.battle_turn", return_value=state), patch(
            "combat_service.update_current_hp"
        ), patch("combat_service.grant_reward_once", return_value=True) as grant, patch(
            "combat_service.record_alpha_test_activity"
        ), patch("combat_service.delete_battle_session"):
            result = await _execute_battle_action_once(user_id, "attack")

        self.assertTrue(result["ok"])
        self.assertEqual(result["outcome"], "victory")
        self.assertTrue(result["winter_boss"])
        kwargs = grant.call_args.kwargs
        self.assertIn("winter_final_boss_done", kwargs["extra_flags"])
        self.assertEqual(kwargs["extra_items"], {"snowflake_shard": 5, "winter_heart": 1})
        self.assertEqual([item["id"] for item in result["reward_items"]], ["snowflake_shard", "winter_heart"])

    async def test_retreat_removes_pending_marker_without_consuming_boss_reward(self):
        user_id = 981005
        player = {"id": user_id, "hp": 120, "current_hp": 64, "damage": 12,
                  "armor": 6, "floor": 1, "tower_cleared": 0, "equipment": ""}
        state = self._boss_state()
        progress = {"scene": 0, "flags": ["winter_final_boss_pending", "winter_campaign_done_13"],
                    "completed": False}
        with patch("combat_service.get_player", return_value=player), patch(
            "combat_service.get_battle_session", return_value=state
        ), patch("combat_service.update_current_hp"), patch(
            "combat_service.get_story_progress", return_value=progress
        ), patch("combat_service.set_story_progress") as save_progress, patch(
            "combat_service.resolve_world_event_once"
        ) as resolve, patch("combat_service.delete_battle_session"):
            result = await _execute_battle_action_once(user_id, "escape")

        self.assertTrue(result["ok"])
        self.assertTrue(result["winter_boss"])
        self.assertNotIn("winter_final_boss_pending", save_progress.call_args.args[2])
        resolve.assert_not_called()


if __name__ == "__main__":
    unittest.main()
