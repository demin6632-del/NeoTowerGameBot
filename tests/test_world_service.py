import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import database
from database import init_db
from world_service import perform_world_action


PLAYER_PROGRESS = {"scene": 0, "flags": [], "completed": False}


class WorldServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        database_path = os.path.join(self.temp.name, "world-tests.db")
        database_patches = [
            patch.object(database, "DATABASE", database_path),
            patch.object(database, "DATABASE_URL", None),
        ]
        self.addCleanup(self.temp.cleanup)
        for item in database_patches:
            item.start()
            self.addCleanup(item.stop)
        init_db()

        inventory_patch = patch("world_service.get_inventory", return_value=[])
        inventory_patch.start()
        self.addCleanup(inventory_patch.stop)

    async def test_random_event_serial_does_not_collide_with_legacy_markers(self):
        from world_service import _next_event_serial
        self.assertEqual(_next_event_serial(["world_event_seen_0_0_4"], "0_0"), 5)

    async def test_coordinate_chest_spawn_is_stable(self):
        from world import coordinate_chest
        self.assertEqual(coordinate_chest(0, 0), coordinate_chest(0, 0))
        self.assertEqual(coordinate_chest(0, 0)["id"], "ordinary")

    async def test_chest_discovery_persists_pending_marker(self):
        chest = {"id": "ordinary", "name": "Обычный сундук",
                 "description": "Старый сундук.", "image": "props/iron_chest.png"}
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.coordinate_chest", return_value=chest
        ), patch("world_service.set_story_progress") as save:
            result = await perform_world_action(42, "chest")
        self.assertEqual(result["status"], "chest_discovered")
        self.assertIn("world_chest_pending_0_0", save.call_args.args[2])

    async def test_open_chest_grants_stable_reward_once(self):
        chest = {"id": "ordinary", "name": "Обычный сундук"}
        reward_data = {
            "xp": 20, "credits": 30, "material": "scrap_metal",
            "material_quantity": 2, "bonus_item": "health_potion",
            "bonus_quantity": 1, "loot_tier": "common",
            "loot_tier_label": "Обычная",
        }
        progress = {**PLAYER_PROGRESS, "flags": ["world_chest_pending_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.coordinate_chest", return_value=chest
        ), patch("world_service.coordinate_chest_reward", return_value=reward_data), patch(
            "world_service.grant_reward_once", return_value=True
        ) as grant:
            result = await perform_world_action(42, "open_chest")
        self.assertEqual(result["status"], "chest_opened")
        self.assertEqual(grant.call_args.args[1], "world_chest_done_0_0")
        self.assertEqual(grant.call_args.kwargs["item"], "scrap_metal")
        self.assertEqual(grant.call_args.kwargs["item_quantity"], 2)
        self.assertEqual(grant.call_args.kwargs["extra_items"], {"health_potion": 1})
        self.assertEqual(grant.call_args.kwargs["remove_flags"], ["world_chest_pending_0_0"])

    async def test_locked_chest_requires_key_without_consuming_or_rewarding(self):
        chest = {"id": "locked", "name": "Запертый сундук",
                 "required_key": "common_key", "required_key_name": "🗝️ Медный ключ"}
        progress = {**PLAYER_PROGRESS, "flags": ["world_chest_pending_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.coordinate_chest", return_value=chest
        ), patch("world_service.get_inventory", return_value=[]), patch(
            "world_service.grant_reward_once"
        ) as grant:
            result = await perform_world_action(42, "open_chest")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "missing_chest_key")
        self.assertEqual(result["required_key"], "common_key")
        grant.assert_not_called()

    async def test_locked_chest_consumes_one_key_with_one_time_reward(self):
        chest = {"id": "locked", "name": "Запертый сундук",
                 "required_key": "common_key", "required_key_name": "🗝️ Медный ключ"}
        reward_data = {
            "xp": 20, "credits": 30, "material": "scrap_metal",
            "material_quantity": 2, "bonus_item": "health_potion",
            "bonus_quantity": 1, "loot_tier": "common",
            "loot_tier_label": "Обычная",
        }
        progress = {**PLAYER_PROGRESS, "flags": ["world_chest_pending_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.coordinate_chest", return_value=chest
        ), patch("world_service.coordinate_chest_reward", return_value=reward_data), patch(
            "world_service.get_inventory", return_value=["common_key"]
        ), patch("world_service.grant_reward_once", return_value=True) as grant:
            result = await perform_world_action(42, "open_chest")
        self.assertEqual(result["status"], "chest_opened")
        self.assertEqual(grant.call_args.kwargs["consume_item"], "common_key")

    async def test_chest_cannot_be_opened_twice(self):
        chest = {"id": "ordinary", "name": "Обычный сундук"}
        progress = {**PLAYER_PROGRESS, "flags": ["world_chest_done_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.coordinate_chest", return_value=chest
        ), patch("world_service.grant_reward_once") as grant:
            result = await perform_world_action(42, "open_chest")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "chest_unavailable")
        grant.assert_not_called()

    async def test_chest_key_drop_pools_are_valid_and_region_gated(self):
        from world import BONUS_LOOT_POOLS
        for pool in BONUS_LOOT_POOLS.values():
            self.assertEqual(sum(weight for _, weight in pool), 100)
        self.assertIn(("common_key", 6), BONUS_LOOT_POOLS[1])
        self.assertIn(("ancient_key", 3), BONUS_LOOT_POOLS[2])
        self.assertIn(("cursed_sigil", 1), BONUS_LOOT_POOLS[3])

    async def test_coordinate_search_uses_stable_reward_marker(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward, patch(
            "world_service.record_alpha_test_activity",
            return_value={"earned": [{"label": "Тестовая награда", "credits": 10, "xp": 5}]},
        ):
            result = await perform_world_action(42, "search")
        self.assertEqual(result["status"], "searched")
        self.assertGreater(result["xp"], 0)
        self.assertEqual(reward.call_args.args[1], "world_found_0_0")
        self.assertEqual(reward.call_args.kwargs["item"], result["material"])
        self.assertEqual(reward.call_args.kwargs["item_quantity"], result["material_quantity"])
        self.assertGreaterEqual(result["material_quantity"], 1)
        self.assertLessEqual(result["material_quantity"], 3)
        self.assertIn("bonus_item", result)
        self.assertIn("extra_items", reward.call_args.kwargs)
        self.assertTrue(result["discovery"]["container"])
        self.assertEqual(result["alpha_rewards"][0]["label"], "Тестовая награда")

    async def test_sunken_archive_search_reveals_story_clue_and_sets_story_marker(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_1"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            result = await perform_world_action(42, "search")
        self.assertEqual(result["status"], "searched")
        self.assertIn("ЗАТОНУВШИЙ АРХИВ", result["message"])
        self.assertIn("Погашен изнутри", result["message"])
        self.assertIn("Не впускать того", result["message"])
        extra_flags = reward.call_args.kwargs["extra_flags"]
        self.assertIn("world_looted_sunken_archive", extra_flags)
        self.assertIn("story_archive_echo_seen", extra_flags)
        self.assertTrue(any(flag.startswith("world_cache_bonus_") for flag in extra_flags))

    async def test_search_does_not_repeat_existing_reward(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_found_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "search")
        self.assertEqual(result["status"], "already_searched")
        reward.assert_not_called()

    async def test_event_requires_pending_state_before_reward(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "resolve_event")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "event_unavailable")
        reward.assert_not_called()

    async def test_explore_starts_a_random_event_and_persists_it(self):
        from world import COORDINATE_EVENTS
        event_index = 2
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.random.randrange", return_value=event_index
        ), patch("world_service.set_story_progress") as save:
            result = await perform_world_action(42, "event")
        self.assertEqual(result["status"], "event")
        self.assertEqual(result["message"], COORDINATE_EVENTS[event_index][0])
        self.assertEqual(result["event_index"], event_index)
        saved_flags = save.call_args.args[2]
        self.assertIn(f"world_pending_0_0_{event_index}_0", saved_flags)

    async def test_outer_region_can_roll_its_unique_regional_enemy(self):
        progress = {"scene": 0, "flags": ["world_pos_-4_0"], "completed": False}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.random.randrange", return_value=99
        ), patch("world_service.random.choice", return_value=9), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(42, "event")
        self.assertEqual(result["status"], "event")
        self.assertIn("болотный пожиратель", result["message"])
        self.assertIn("world_pending_-4_0_9_0", save.call_args.args[2])

    async def test_outer_region_can_roll_its_roaming_enemy(self):
        progress = {"scene": 0, "flags": ["world_pos_5_0"], "completed": False}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.random.randrange", return_value=99
        ), patch("world_service.random.choice", return_value=14), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(42, "event")
        self.assertEqual(result["status"], "event")
        self.assertIn("пепельный легионер", result["message"].lower())
        self.assertIn("world_pending_5_0_14_0", save.call_args.args[2])

    async def test_roaming_enemy_choice_starts_configured_world_battle(self):
        from world import REGIONAL_ROAMING_ENCOUNTERS
        progress = {
            "scene": 0,
            "flags": ["world_pos_5_0", "world_pending_5_0_14_0"],
            "completed": False,
        }
        started = {"ok": True, "state": {"enemy": {"name": "Пепельный легионер"}}}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "combat_service.start_world_encounter", new=AsyncMock(return_value=started)
        ) as battle:
            result = await perform_world_action(42, "resolve_event", "fight")
        self.assertEqual(result["status"], "world_battle")
        self.assertEqual(result["battle_state"]["enemy"]["name"], "Пепельный легионер")
        args = battle.await_args.args
        self.assertEqual(args[3], REGIONAL_ROAMING_ENCOUNTERS[14]["xp"])
        self.assertEqual(args[4], REGIONAL_ROAMING_ENCOUNTERS[14]["credits"])
        self.assertEqual(battle.await_args.kwargs["enemy_config"], REGIONAL_ROAMING_ENCOUNTERS[14])

    async def test_random_event_can_be_resolved_and_rewarded_once(self):
        from world import COORDINATE_EVENTS
        event_index = 2
        pending = f"world_pending_0_0_{event_index}_0"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            result = await perform_world_action(42, "resolve_event")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual(result["xp"], COORDINATE_EVENTS[event_index][2])
        self.assertEqual(reward.call_args.args[1], "world_event_seen_0_0_0")
        self.assertEqual(reward.call_args.kwargs["remove_flags"], [pending])

    async def test_random_event_accepts_a_selected_alternative_choice(self):
        from world import COORDINATE_EVENT_CHOICES
        event_index = 2
        pending = f"world_pending_0_0_{event_index}_0"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        selected = COORDINATE_EVENT_CHOICES[event_index][1]
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            result = await perform_world_action(42, "resolve_event", choice=selected[0])
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual(result["xp"], selected[2])
        self.assertEqual(result["credits"], selected[3])
        self.assertEqual(reward.call_args.args[2:4], selected[2:4])

    async def test_high_risk_event_uses_explicit_capped_penalty_and_consumes_pending_marker(self):
        from world import COORDINATE_EVENT_PENALTIES
        event_index = 5
        pending = f"world_pending_0_0_{event_index}_3"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.resolve_world_event_once", return_value=7
        ) as resolve, patch("world_service.grant_reward_once") as reward:
            result = await perform_world_action(42, "resolve_event", choice="rush")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual(result["credits"], -7)
        self.assertIn("потеряно 7 кредитов", result["message"])
        resolve.assert_called_once_with(
            42, "world_event_seen_0_0_3", 12, remove_flags=[pending], hp_damage=16
        )
        self.assertEqual(result["hp_damage"], 16)
        reward.assert_not_called()

    async def test_coordinate_trap_discovery_persists_pending_marker(self):
        trap = {
            "name": "Тестовая ловушка", "description": "Описание",
            "hp_damage": 12, "careful_chance": 80, "swift_chance": 60,
            "xp": 20, "credits": 14, "material": "beast_hide",
            "material_quantity": 1,
        }
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.coordinate_trap", return_value=trap
        ), patch("world_service.set_story_progress") as save:
            result = await perform_world_action(42, "trap")
        self.assertEqual(result["status"], "trap")
        self.assertIn("world_trap_pending_0_0", save.call_args.args[2])

    async def test_coordinate_trap_failure_applies_damage_and_consumes_pending_marker(self):
        trap = {
            "name": "Тестовая ловушка", "description": "Описание",
            "hp_damage": 12, "careful_chance": 80, "swift_chance": 60,
            "xp": 20, "credits": 14, "material": "beast_hide",
            "material_quantity": 1,
        }
        progress = {**PLAYER_PROGRESS, "flags": ["world_trap_pending_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.coordinate_trap", return_value=trap
        ), patch("world_service.coordinate_trap_disarm_success", return_value=False), patch(
            "world_service.resolve_world_event_once", return_value=0
        ) as resolve, patch("world_service.grant_reward_once") as reward:
            result = await perform_world_action(42, "resolve_trap", choice="careful")
        self.assertEqual(result["status"], "trap_failed")
        self.assertEqual(result["hp_damage"], 12)
        resolve.assert_called_once_with(
            42, "world_trap_done_0_0", credits_loss=0,
            remove_flags=["world_trap_pending_0_0"], hp_damage=12,
        )
        reward.assert_not_called()

    async def test_coordinate_trap_success_grants_reward_and_material_once(self):
        trap = {
            "name": "Тестовая ловушка", "description": "Описание",
            "hp_damage": 12, "careful_chance": 80, "swift_chance": 60,
            "xp": 20, "credits": 14, "material": "beast_hide",
            "material_quantity": 1,
        }
        progress = {**PLAYER_PROGRESS, "flags": ["world_trap_pending_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.coordinate_trap", return_value=trap
        ), patch("world_service.coordinate_trap_disarm_success", return_value=True), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            result = await perform_world_action(42, "resolve_trap", choice="careful")
        self.assertEqual(result["status"], "trap_disarmed")
        self.assertEqual((result["xp"], result["credits"]), (20, 14))
        self.assertEqual(result["material"], "beast_hide")
        reward.assert_called_once_with(
            42, "world_trap_done_0_0", 20, 14, item="beast_hide",
            item_quantity=1, remove_flags=["world_trap_pending_0_0"],
        )

    async def test_coordinate_trap_cannot_be_resolved_twice(self):
        trap = {
            "name": "Тестовая ловушка", "description": "Описание",
            "hp_damage": 12, "careful_chance": 80, "swift_chance": 60,
            "xp": 20, "credits": 14, "material": "beast_hide",
            "material_quantity": 1,
        }
        progress = {**PLAYER_PROGRESS, "flags": ["world_trap_done_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.coordinate_trap", return_value=trap
        ), patch("world_service.grant_reward_once") as reward, patch(
            "world_service.resolve_world_event_once"
        ) as resolve:
            result = await perform_world_action(42, "resolve_trap", choice="careful")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "trap_unavailable")
        reward.assert_not_called()
        resolve.assert_not_called()

    async def test_trap_disarm_success_grants_material_and_reward_once(self):
        pending = "world_pending_0_0_5_3"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.random.randrange", return_value=20
        ), patch("world_service.grant_reward_once", return_value=True) as reward:
            result = await perform_world_action(42, "resolve_event", choice="disarm")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual((result["xp"], result["credits"]), (18, 8))
        self.assertEqual(result["material"], "scrap_metal")
        self.assertGreaterEqual(result["material_quantity"], 1)
        self.assertEqual(reward.call_args.args[1], "world_event_seen_0_0_3")
        self.assertEqual(reward.call_args.kwargs["item"], "scrap_metal")
        self.assertEqual(reward.call_args.kwargs["remove_flags"], [pending])

    async def test_trap_disarm_failure_applies_hp_damage_and_consumes_event_without_loot(self):
        pending = "world_pending_0_0_5_3"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.random.randrange", return_value=95
        ), patch("world_service.resolve_world_event_once", return_value=0) as resolve, patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "resolve_event", choice="disarm")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual(result["hp_damage"], 14)
        self.assertIn("ловушка сработала", result["message"])
        resolve.assert_called_once_with(
            42, "world_event_seen_0_0_3", 0, remove_flags=[pending], hp_damage=14
        )
        reward.assert_not_called()

    async def test_ambush_escape_applies_bounded_treatment_cost(self):
        pending = "world_pending_0_0_7_4"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.resolve_world_event_once", return_value=9
        ) as resolve, patch("world_service.grant_reward_once") as reward:
            result = await perform_world_action(42, "resolve_event", choice="break")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual(result["credits"], -9)
        self.assertIn("засаду", result["message"])
        self.assertIn("ранение", result["message"])
        resolve.assert_called_once_with(42, "world_event_seen_0_0_4", 22, remove_flags=[pending], hp_damage=18)
        reward.assert_not_called()

    async def test_carefully_disarming_rare_relic_grants_large_one_time_reward(self):
        from world import COORDINATE_EVENTS
        pending = "world_pending_0_0_8_2"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            result = await perform_world_action(42, "resolve_event", choice="disarm")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual((result["xp"], result["credits"]), (30, 35))
        self.assertIn("world_event_seen_0_0_2", reward.call_args.args)
        self.assertEqual(reward.call_args.args[2:4], (30, 35))
        self.assertEqual(reward.call_args.kwargs["remove_flags"], [pending])

    async def test_grabbing_rare_relic_triggers_treatment_cost_instead_of_reward(self):
        pending = "world_pending_0_0_8_5"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.resolve_world_event_once", return_value=4
        ) as resolve, patch("world_service.grant_reward_once") as reward:
            result = await perform_world_action(42, "resolve_event", choice="snatch")
        self.assertEqual(result["credits"], -4)
        self.assertIn("Защитная печать", result["message"])
        resolve.assert_called_once_with(42, "world_event_seen_0_0_5", 16, remove_flags=[pending], hp_damage=12)
        reward.assert_not_called()

    async def test_safe_village_rest_restores_health(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.rest_player",
            return_value={"ok": True, "healed": 40, "current_hp": 80, "max_hp": 120, "credits_spent": 20}
        ) as rest:
            result = await perform_world_action(42, "rest")
        self.assertEqual(result["status"], "rested")
        self.assertEqual(result["hp"], 80)
        rest.assert_called_once_with(42, 20, 40)

    async def test_safe_village_rest_is_not_available_elsewhere(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_1_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.rest_player"
        ) as rest:
            result = await perform_world_action(42, "rest")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "rest_not_here")
        rest.assert_not_called()

    async def test_declining_hazard_has_no_penalty(self):
        pending = "world_pending_0_0_5_0"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward, patch("world_service.resolve_world_event_once") as resolve:
            result = await perform_world_action(42, "resolve_event", choice="retreat")
        self.assertEqual(result["status"], "event_resolved")
        self.assertEqual(result["credits"], 0)
        resolve.assert_not_called()
        reward.assert_called_once()

    async def test_random_event_rejects_unknown_choice_without_reward(self):
        pending = "world_pending_0_0_2_0"
        progress = {**PLAYER_PROGRESS, "flags": [pending]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "resolve_event", choice="unknown")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_event_choice")
        reward.assert_not_called()

    async def test_new_random_event_is_available_after_previous_event(self):
        flags = ["world_event_seen_0_0_0"]
        progress = {**PLAYER_PROGRESS, "flags": flags}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.random.randrange", return_value=4
        ), patch("world_service.set_story_progress") as save:
            result = await perform_world_action(42, "event")
        self.assertEqual(result["status"], "event")
        self.assertIn("world_pending_0_0_4_1", save.call_args.args[2])

    async def test_marta_starts_and_completes_existing_archive_quest(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.set_story_progress"
        ) as save:
            started = await perform_world_action(42, "marta")
        self.assertEqual(started["status"], "quest_started")
        save.assert_called_once()
        progress = {**PLAYER_PROGRESS, "flags": ["quest_archive_started", "world_looted_sunken_archive", "world_found_1_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "marta")
        self.assertEqual(completed["status"], "quest_completed")
        reward.assert_called_once_with(42, "quest_archive_done", 70, 60)


    async def test_marta_requires_archive_page_and_forest_witness_before_report(self):
        partial = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_0", "quest_archive_started", "world_looted_sunken_archive"
        ]}
        with patch("world_service.get_story_progress", return_value=partial), patch(
            "world_service.grant_reward_once"
        ) as reward:
            waiting = await perform_world_action(42, "marta")
        self.assertEqual(waiting["status"], "quest_waiting")
        self.assertIn("Шепчущем лесу", waiting["message"])
        reward.assert_not_called()

        ready = {**PLAYER_PROGRESS, "flags": partial["flags"] + ["world_found_1_0"]}
        with patch("world_service.get_story_progress", return_value=ready), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "marta")
        self.assertEqual(completed["status"], "quest_completed")
        reward.assert_called_once_with(42, "quest_archive_done", 70, 60)

    async def test_marta_does_not_complete_quest_before_archive_is_found(self):
        progress = {**PLAYER_PROGRESS, "flags": ["quest_archive_started"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "marta")
        self.assertEqual(result["status"], "quest_waiting")
        reward.assert_not_called()

    async def test_marta_completion_is_idempotent_after_reward_marker_exists(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "quest_archive_started", "quest_archive_done", "quest_scout_done",
            "quest_mire_done", "quest_watchfire_chain_done"
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "marta")
        self.assertEqual(result["status"], "story_revealed")
        reward.assert_not_called()

    async def test_marta_watchfire_chain_requires_all_three_reports(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_0", "quest_archive_done", "quest_scout_done"
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            waiting = await perform_world_action(42, "marta")
        self.assertEqual(waiting["status"], "quest_waiting")
        self.assertIn("знак искательницы Иары", waiting["message"])
        reward.assert_not_called()

        ready = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_0", "quest_archive_done", "quest_scout_done", "quest_mire_done"
        ]}
        with patch("world_service.get_story_progress", return_value=ready), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "marta")
        self.assertEqual(completed["status"], "quest_completed")
        self.assertEqual((completed["xp"], completed["credits"]), (90, 80))
        reward.assert_called_once_with(
            42, "quest_watchfire_chain_done", 90, 80,
            extra_flags=["story_fourth_watchfire_unlocked"],
        )

    async def test_marta_watchfire_chain_cannot_pay_twice(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_0", "quest_archive_done", "quest_scout_done",
            "quest_mire_done", "quest_watchfire_chain_done"
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(42, "marta")
        self.assertEqual(result["status"], "story_revealed")
        reward.assert_not_called()

    async def test_marta_is_only_available_at_starting_village(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_2_1"]}
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(42, "marta")
        self.assertEqual(result["error"], "marta_not_here")


    async def test_scout_quest_requires_forest_search_and_rewards_once(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_1_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            started = await perform_world_action(42, "scout")
        self.assertEqual(started["status"], "quest_started")
        self.assertIn("quest_scout_started", save.call_args.args[2])

        active = {**PLAYER_PROGRESS, "flags": ["world_pos_1_0", "quest_scout_started"]}
        with patch("world_service.get_story_progress", return_value=active), patch(
            "world_service.grant_reward_once"
        ) as reward:
            waiting = await perform_world_action(42, "scout")
        self.assertEqual(waiting["status"], "quest_waiting")
        reward.assert_not_called()

        found = {**PLAYER_PROGRESS, "flags": ["world_pos_1_0", "quest_scout_started", "world_found_1_0", "world_found_0_-1"]}
        with patch("world_service.get_story_progress", return_value=found), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "scout")
        self.assertEqual(completed["status"], "quest_completed")
        reward.assert_called_once_with(42, "quest_scout_done", 55, 45)

    async def test_keeper_quest_requires_cemetery_search(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_-1", "quest_keeper_started"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            waiting = await perform_world_action(42, "keeper")
        self.assertEqual(waiting["status"], "quest_waiting")
        reward.assert_not_called()

        found = {**PLAYER_PROGRESS, "flags": ["world_pos_0_-1", "quest_keeper_started", "world_found_0_-1", "world_found_-1_0"]}
        with patch("world_service.get_story_progress", return_value=found), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "keeper")
        self.assertEqual(completed["status"], "quest_completed")
        reward.assert_called_once_with(42, "quest_keeper_done", 65, 50)

    async def test_mire_quest_requires_bog_search_and_rewards_once(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_-1_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            started = await perform_world_action(42, "mire")
        self.assertEqual(started["status"], "quest_started")
        self.assertIn("quest_mire_started", save.call_args.args[2])

        active = {**PLAYER_PROGRESS, "flags": ["world_pos_-1_0", "quest_mire_started"]}
        with patch("world_service.get_story_progress", return_value=active), patch(
            "world_service.grant_reward_once"
        ) as reward:
            waiting = await perform_world_action(42, "mire")
        self.assertEqual(waiting["status"], "quest_waiting")
        reward.assert_not_called()

        found = {**PLAYER_PROGRESS, "flags": ["world_pos_-1_0", "quest_mire_started", "world_found_-1_0", "world_looted_sunken_archive"]}
        with patch("world_service.get_story_progress", return_value=found), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "mire")
        self.assertEqual(completed["status"], "quest_completed")
        reward.assert_called_once_with(42, "quest_mire_done", 75, 55)

    async def test_mire_npc_is_only_available_at_bog_landmark(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(42, "mire")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "mire_not_here")

    async def test_cartographer_quest_requires_observatory_search_and_rewards_once(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_2_0"]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            started = await perform_world_action(42, "cartographer")
        self.assertEqual(started["status"], "quest_started")
        self.assertIn("quest_observatory_started", save.call_args.args[2])

        active = {**PLAYER_PROGRESS, "flags": ["world_pos_2_0", "quest_observatory_started"]}
        with patch("world_service.get_story_progress", return_value=active), patch(
            "world_service.grant_reward_once"
        ) as reward:
            waiting = await perform_world_action(42, "cartographer")
        self.assertEqual(waiting["status"], "quest_waiting")
        reward.assert_not_called()

        found = {**PLAYER_PROGRESS, "flags": ["world_pos_2_0", "quest_observatory_started", "world_found_2_0", "world_found_1_0"]}
        with patch("world_service.get_story_progress", return_value=found), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "cartographer")
        self.assertEqual(completed["status"], "quest_completed")
        reward.assert_called_once_with(42, "quest_observatory_done", 85, 65)

    async def test_cartographer_is_only_available_at_observatory(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_0"]}
        with patch("world_service.get_story_progress", return_value=progress):
            result = await perform_world_action(42, "cartographer")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "cartographer_not_here")

    async def test_new_npcs_are_only_available_at_their_landmarks(self):
        for npc, position in (("scout", "world_pos_0_0"), ("keeper", "world_pos_1_0")):
            progress = {**PLAYER_PROGRESS, "flags": [position]}
            with patch("world_service.get_story_progress", return_value=progress):
                result = await perform_world_action(42, npc)
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], f"{npc}_not_here")


    async def test_npc_offer_does_not_start_quest_until_accepted(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.set_story_progress"
        ) as save:
            offer = await perform_world_action(42, "marta", choice="offer")
        self.assertEqual(offer["status"], "quest_offer")
        self.assertEqual([item["id"] for item in offer["choices"]], ["accept", "decline"])
        save.assert_not_called()

    async def test_player_can_decline_then_accept_later_without_losing_world_discoveries(self):
        discovered = {**PLAYER_PROGRESS, "flags": ["world_looted_sunken_archive"]}
        with patch("world_service.get_story_progress", return_value=discovered), patch(
            "world_service.set_story_progress"
        ) as save:
            declined = await perform_world_action(42, "marta", choice="decline")
        self.assertEqual(declined["status"], "quest_declined")
        declined_flags = save.call_args.args[2]
        self.assertIn("world_looted_sunken_archive", declined_flags)
        self.assertIn("quest_archive_started_declined", declined_flags)
        self.assertNotIn("quest_archive_started", declined_flags)

        declined_progress = {**discovered, "flags": declined_flags}
        with patch("world_service.get_story_progress", return_value=declined_progress), patch(
            "world_service.set_story_progress"
        ) as save:
            accepted = await perform_world_action(42, "marta", choice="accept")
        self.assertEqual(accepted["status"], "quest_started")
        accepted_flags = save.call_args.args[2]
        self.assertIn("quest_archive_started", accepted_flags)
        self.assertNotIn("quest_archive_started_declined", accepted_flags)
        self.assertIn("world_looted_sunken_archive", accepted_flags)

    async def test_active_quest_can_be_cancelled_and_reaccepted_without_erasing_findings(self):
        active = {**PLAYER_PROGRESS, "flags": [
            "quest_archive_started", "world_looted_sunken_archive", "world_found_0_1"
        ]}
        with patch("world_service.get_story_progress", return_value=active), patch(
            "world_service.set_story_progress"
        ) as save:
            cancelled = await perform_world_action(42, "marta", choice="decline")
        self.assertEqual(cancelled["status"], "quest_declined")
        cancelled_flags = save.call_args.args[2]
        self.assertNotIn("quest_archive_started", cancelled_flags)
        self.assertIn("world_found_0_1", cancelled_flags)
        self.assertIn("world_looted_sunken_archive", cancelled_flags)

        cancelled_progress = {**active, "flags": cancelled_flags}
        with patch("world_service.get_story_progress", return_value=cancelled_progress), patch(
            "world_service.set_story_progress"
        ) as save:
            accepted = await perform_world_action(42, "marta", choice="accept")
        self.assertEqual(accepted["status"], "quest_started")
        self.assertIn("world_found_0_1", save.call_args.args[2])

    async def test_unknown_quest_decision_is_rejected(self):
        with patch("world_service.get_story_progress", return_value=PLAYER_PROGRESS), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(42, "marta", choice="delete")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_quest_choice")
        save.assert_not_called()


    async def test_three_watchfires_unlock_the_hidden_fourth_signal_once(self):
        ready = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_0", "quest_archive_done", "quest_scout_done", "quest_mire_done"
        ]}
        with patch("world_service.get_story_progress", return_value=ready), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            completed = await perform_world_action(42, "marta")
        self.assertEqual(completed["status"], "quest_completed")
        self.assertEqual(
            reward.call_args.kwargs["extra_flags"],
            ["story_fourth_watchfire_unlocked"],
        )

        chain_done = {**PLAYER_PROGRESS, "flags": ready["flags"] + [
            "quest_watchfire_chain_done", "story_fourth_watchfire_unlocked"
        ]}
        with patch("world_service.get_story_progress", return_value=chain_done), patch(
            "world_service.set_story_progress"
        ) as save:
            reveal = await perform_world_action(42, "marta")
        self.assertEqual(reveal["status"], "story_revealed")
        self.assertIn("ПОСЛЕДНИЙ ЗНАМЕНОСЕЦ", reveal["message"])
        self.assertIn("четвёртый сигнал", reveal["message"])
        self.assertIn("story_last_bearer_revealed", save.call_args.args[2])

        with patch("world_service.get_story_progress", return_value={
            **chain_done, "flags": chain_done["flags"] + ["story_last_bearer_revealed"]
        }):
            repeated = await perform_world_action(42, "marta")
        self.assertEqual(repeated["status"], "quest_done")


    async def test_memory_routes_trigger_distinct_one_time_world_events(self):
        routes = {
            "elian": ("open_seal", "АРХИВ ХРАНИТЕЛЕЙ"),
            "solo": ("descend", "ТАЙНЫЙ ПРОХОД"),
            "hunted": ("hide_villagers", "СЛЕД ОХОТНИКА"),
        }
        for index, (route, (choice, title)) in enumerate(routes.items(), start=80):
            with self.subTest(route=route):
                flags = [
                    "world_pos_0_1", f"story_memory_route:{route}",
                    "dialogue:marta:aftermath",
                ]
                progress = {**PLAYER_PROGRESS, "flags": flags}
                with patch("world_service.get_story_progress", return_value=progress), patch(
                    "world_service.set_story_progress"
                ) as save:
                    event = await perform_world_action(index, "event")
                self.assertEqual(event["status"], "event")
                self.assertIn(title, event["message"])
                self.assertEqual(event["choices"][0]["id"], choice)
                self.assertIn(f"story_route_pending:{route}", save.call_args.args[2])

                pending = {**progress, "flags": flags + [f"story_route_pending:{route}"]}
                with patch("world_service.get_story_progress", return_value=pending), patch(
                    "world_service.grant_reward_once", return_value=True
                ) as reward:
                    resolved = await perform_world_action(index, "resolve_event", choice=choice)
                self.assertEqual(resolved["status"], "event_resolved")
                self.assertEqual((resolved["xp"], resolved["credits"]), (45, 35))
                self.assertEqual(
                    reward.call_args.args[1], f"story_route_event_done:{route}"
                )
                self.assertIn(
                    f"story_route_outcome:{route}:{choice}",
                    reward.call_args.kwargs["extra_flags"],
                )
                self.assertEqual(
                    reward.call_args.kwargs["remove_flags"],
                    [f"story_route_pending:{route}"],
                )

    async def test_memory_route_event_rejects_invalid_choice_without_reward(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_1", "story_memory_route:hunted",
            "dialogue:marta:aftermath", "story_route_pending:hunted",
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(91, "resolve_event", choice="fight")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_event_choice")
        reward.assert_not_called()

    async def test_memory_route_event_is_not_repeated_after_completion(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_1", "story_memory_route:solo",
            "dialogue:marta:aftermath", "story_route_event_done:solo",
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.random.randrange", side_effect=[99, 0]
        ):
            result = await perform_world_action(92, "event")
        self.assertNotEqual(result.get("message", ""), "ТАЙНЫЙ ПРОХОД")
        self.assertNotIn("story_route_pending:solo", progress["flags"])

    async def test_archive_witness_unlocks_a_second_distinct_event_for_each_route(self):
        followups = {
            "elian": ("open_with_elian", "ЗАПИСЬ СВИДЕТЕЛЯ"),
            "solo": ("take_key", "ЗАЛ БЕЗ ДВЕРЕЙ"),
            "hunted": ("verify_marks", "ТРИ ЛОЖНЫЕ МЕТКИ"),
        }
        for index, (route, (choice, title)) in enumerate(followups.items(), start=100):
            with self.subTest(route=route):
                flags = [
                    "world_pos_0_1", f"story_memory_route:{route}",
                    f"story_route_event_done:{route}",
                    f"story_route_followup_unlocked:{route}",
                ]
                progress = {**PLAYER_PROGRESS, "flags": flags}
                with patch("world_service.get_story_progress", return_value=progress), patch(
                    "world_service.set_story_progress"
                ) as save:
                    event = await perform_world_action(index, "event")
                self.assertEqual(event["status"], "event")
                self.assertIn(title, event["message"])
                self.assertEqual(event["choices"][0]["id"], choice)
                self.assertIn(f"story_route_followup_pending:{route}", save.call_args.args[2])

                pending = {
                    **progress,
                    "flags": flags + [f"story_route_followup_pending:{route}"],
                }
                with patch("world_service.get_story_progress", return_value=pending), patch(
                    "world_service.grant_reward_once", return_value=True
                ) as reward:
                    resolved = await perform_world_action(index, "resolve_event", choice=choice)
                self.assertEqual(resolved["status"], "event_resolved")
                self.assertEqual((resolved["xp"], resolved["credits"]), (55, 45))
                self.assertEqual(
                    reward.call_args.args[1], f"story_route_followup_done:{route}"
                )
                self.assertIn(
                    f"story_route_followup_outcome:{route}:{choice}",
                    reward.call_args.kwargs["extra_flags"],
                )
                self.assertEqual(
                    reward.call_args.kwargs["remove_flags"],
                    [f"story_route_followup_pending:{route}"],
                )

    async def test_followup_event_rejects_invalid_choice_without_reward(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_1", "story_memory_route:solo",
            "story_route_event_done:solo",
            "story_route_followup_unlocked:solo",
            "story_route_followup_pending:solo",
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(110, "resolve_event", choice="teleport")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_event_choice")
        reward.assert_not_called()

    async def test_third_stage_opens_distinct_first_floor_consequences_for_each_route(self):
        branches = {
            "elian": ("seal_record", "КОМНАТА СВИДЕТЕЛЯ"),
            "solo": ("open_personal_gate", "ПЛОЩАДКА ПЕРВОГО ЯРУСА"),
            "hunted": ("prepare_ambush", "ОТРАЖЕНИЕ ОХОТНИКА"),
        }
        for index, (route, (choice, title)) in enumerate(branches.items(), start=120):
            with self.subTest(route=route):
                flags = [
                    "world_pos_0_1", f"story_memory_route:{route}",
                    f"story_route_followup_done:{route}",
                    f"story_route_followup_outcome:{route}:completed",
                ]
                progress = {**PLAYER_PROGRESS, "flags": flags}
                with patch("world_service.get_story_progress", return_value=progress), patch(
                    "world_service.set_story_progress"
                ) as save:
                    event = await perform_world_action(index, "event")
                self.assertEqual(event["status"], "event")
                self.assertIn(title, event["message"])
                self.assertEqual(event["choices"][0]["id"], choice)
                self.assertIn(f"story_route_third_pending:{route}", save.call_args.args[2])

                pending = {
                    **progress,
                    "flags": flags + [f"story_route_third_pending:{route}"],
                }
                with patch("world_service.get_story_progress", return_value=pending), patch(
                    "world_service.grant_reward_once", return_value=True
                ) as reward:
                    resolved = await perform_world_action(index, "resolve_event", choice=choice)
                self.assertEqual(resolved["status"], "event_resolved")
                self.assertEqual((resolved["xp"], resolved["credits"]), (70, 60))
                self.assertEqual(
                    reward.call_args.args[1], f"story_route_third_done:{route}"
                )
                self.assertIn(
                    f"story_route_third_outcome:{route}:{choice}",
                    reward.call_args.kwargs["extra_flags"],
                )
                self.assertEqual(
                    reward.call_args.kwargs["remove_flags"],
                    [f"story_route_third_pending:{route}"],
                )

    async def test_third_stage_rejects_invalid_choice_without_reward(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_1", "story_memory_route:hunted",
            "story_route_followup_done:hunted",
            "story_route_third_pending:hunted",
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(130, "resolve_event", choice="attack_now")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_event_choice")
        reward.assert_not_called()


    async def test_branch_outcome_unlocks_its_own_explorable_first_floor_site(self):
        branches = {
            "elian": ("seal_record", (1, 1), "ХРАНИЛИЩЕ СВИДЕТЕЛЯ", "enter_vault"),
            "solo": ("open_personal_gate", (0, 2), "ГАЛЕРЕЯ БЕЗ ИМЁН", "claim_compass"),
            "hunted": ("prepare_ambush", (-1, 1), "ЗЕРКАЛЬНАЯ ЛОВУШКА", "study_hunter_trace"),
        }
        from world import generate_tile
        for index, (route, (branch_choice, position, title, site_choice)) in enumerate(branches.items(), start=140):
            with self.subTest(route=route):
                x, y = position
                flags = [
                    f"world_pos_{x}_{y}",
                    f"story_memory_route:{route}",
                    f"story_route_third_done:{route}",
                    f"story_route_third_outcome:{route}:{branch_choice}",
                ]
                tile = generate_tile(x, y)
                self.assertTrue(tile["landmark"])
                self.assertIn(title.title(), tile["name"].title())

                progress = {**PLAYER_PROGRESS, "flags": flags}
                with patch("world_service.get_story_progress", return_value=progress), patch(
                    "world_service.set_story_progress"
                ) as save:
                    event = await perform_world_action(index, "event")
                self.assertEqual(event["status"], "event")
                self.assertIn(title, event["message"])
                self.assertEqual(event["choices"][0]["id"], site_choice)
                pending_flag = f"story_route_site_pending:{route}:{branch_choice}"
                self.assertIn(pending_flag, save.call_args.args[2])

                pending = {**progress, "flags": flags + [pending_flag]}
                with patch("world_service.get_story_progress", return_value=pending), patch(
                    "world_service.grant_reward_once", return_value=True
                ) as reward:
                    resolved = await perform_world_action(index, "resolve_event", choice=site_choice)
                self.assertEqual(resolved["status"], "event_resolved")
                self.assertEqual((resolved["xp"], resolved["credits"]), (90, 75))
                self.assertEqual(
                    reward.call_args.args[1],
                    f"story_route_site_done:{route}:{branch_choice}",
                )
                self.assertEqual(
                    reward.call_args.kwargs["remove_flags"], [pending_flag]
                )
                self.assertTrue(
                    reward.call_args.kwargs["extra_flags"][0].startswith(
                        f"story_route_site_clue:{route}:"
                    )
                )

    async def test_branch_site_rejects_invalid_choice_without_reward(self):
        pending_flag = "story_route_site_pending:hunted:break_contact"
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_-1_1", "story_memory_route:hunted", pending_flag,
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(150, "resolve_event", choice="attack_without_warning")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_event_choice")
        reward.assert_not_called()


    async def test_completed_branch_sites_unlock_deeper_chambers_with_one_time_rewards(self):
        branches = {
            "elian": ((1, 1), "story_route_site_done:elian:seal_record", "copy_handprint", "ЗАЛ ПОСЛЕДНЕГО СВИДЕТЕЛЯ"),
            "solo": ((0, 2), "story_route_site_done:solo:open_personal_gate", "secure_route", "НИЖНЯЯ КАРТА БАШНИ"),
            "hunted": ((-1, 1), "story_route_site_done:hunted:prepare_ambush", "shatter_lens", "ГНЕЗДО ОХОТНИКА"),
        }
        for index, (route, (position, site_done, choice, title)) in enumerate(branches.items(), start=160):
            with self.subTest(route=route):
                x, y = position
                flags = [f"world_pos_{x}_{y}", f"story_memory_route:{route}", site_done]
                progress = {**PLAYER_PROGRESS, "flags": flags}
                with patch("world_service.get_story_progress", return_value=progress), patch(
                    "world_service.set_story_progress"
                ) as save:
                    event = await perform_world_action(index, "event")
                self.assertEqual(event["status"], "event")
                self.assertIn(title, event["message"])
                self.assertEqual(event["choices"][0]["id"], choice)
                pending = f"story_route_depth_pending:{route}"
                self.assertIn(pending, save.call_args.args[2])

                pending_progress = {**progress, "flags": flags + [pending]}
                with patch("world_service.get_story_progress", return_value=pending_progress), patch(
                    "world_service.grant_reward_once", return_value=True
                ) as reward:
                    resolved = await perform_world_action(index, "resolve_event", choice=choice)
                self.assertEqual(resolved["status"], "event_resolved")
                self.assertEqual((resolved["xp"], resolved["credits"]), (110, 90))
                self.assertEqual(reward.call_args.args[1], f"story_route_depth_done:{route}")
                self.assertEqual(reward.call_args.args[2:4], (110, 90))
                self.assertTrue(reward.call_args.kwargs["extra_flags"][0].startswith(
                    f"story_route_depth_clue:{route}:"
                ))
                self.assertEqual(reward.call_args.kwargs["remove_flags"], [pending])

    async def test_deeper_chamber_rejects_invalid_choice_without_reward(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_2", "story_memory_route:solo",
            "story_route_site_done:solo:open_personal_gate",
            "story_route_depth_pending:solo",
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(170, "resolve_event", choice="take_everything")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_event_choice")
        reward.assert_not_called()


    async def test_deeper_chamber_pending_choice_cannot_be_resolved_from_another_location(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_0_0", "story_memory_route:solo",
            "story_route_site_done:solo:open_personal_gate",
            "story_route_depth_pending:solo",
        ]}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once"
        ) as reward:
            result = await perform_world_action(171, "resolve_event", choice="secure_route")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "event_not_here")
        reward.assert_not_called()


    async def test_hunted_depth_chamber_starts_a_boss_battle(self):
        progress = {**PLAYER_PROGRESS, "flags": [
            "world_pos_-1_1", "story_memory_route:hunted",
            "story_route_site_done:hunted:prepare_ambush",
            "story_route_depth_pending:hunted",
        ]}
        started = {"ok": True, "state": {"enemy": {"name": "Охотник-отражение"}}}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "combat_service.start_world_encounter", new=AsyncMock(return_value=started)
        ) as battle:
            result = await perform_world_action(172, "resolve_event", choice="challenge_echo")
        self.assertEqual(result["status"], "world_battle")
        self.assertEqual(result["battle_state"]["enemy"]["name"], "Охотник-отражение")
        args = battle.await_args
        self.assertEqual(args.args[1], "story_route_depth_pending:hunted")
        self.assertEqual(args.args[2], "story_route_guardian_done:hunted")
        self.assertEqual(args.args[3:5], (130, 100))
        self.assertTrue(args.kwargs["enemy_config"]["boss"])
        self.assertEqual(args.kwargs["enemy_config"]["loot_tier"], "rare")


    async def test_hunted_guardian_victory_unlocks_final_memory_choice(self):
        flags = [
            "world_pos_-1_1", "story_memory_route:hunted",
            "story_route_site_done:hunted:prepare_ambush",
            "story_route_depth_done:hunted", "story_route_guardian_done:hunted",
        ]
        progress = {**PLAYER_PROGRESS, "flags": flags}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            event = await perform_world_action(173, "event")
        self.assertEqual(event["status"], "event")
        self.assertIn("ПОСЛЕДНЯЯ МАСКА ОХОТНИКА", event["message"])
        self.assertEqual(
            [choice["id"] for choice in event["choices"]],
            ["read_mask_memory", "destroy_mask"],
        )
        pending = "story_guardian_aftermath_pending:hunted"
        self.assertIn(pending, save.call_args.args[2])

        pending_progress = {**progress, "flags": flags + [pending]}
        with patch("world_service.get_story_progress", return_value=pending_progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as reward:
            resolved = await perform_world_action(173, "resolve_event", choice="read_mask_memory")
        self.assertEqual(resolved["status"], "event_resolved")
        self.assertEqual((resolved["xp"], resolved["credits"]), (80, 70))
        self.assertEqual(reward.call_args.args[1:4], (
            "story_guardian_aftermath_done:hunted", 80, 70
        ))
        self.assertIn("story_first_floor_route_unlocked:hunted", reward.call_args.kwargs["extra_flags"])
        self.assertEqual(reward.call_args.kwargs["remove_flags"], [pending])


    async def test_winter_sanctuary_entry_is_separate_and_persists_pending_flag(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_-2"]}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.set_story_progress") as save:
            result = await perform_world_action(42, "winter_enter")
        self.assertEqual(result["status"], "winter_event")
        self.assertEqual([choice["id"] for choice in result["choices"]], ["light_beacon", "touch_altar"])
        self.assertIn("winter_sanctuary_pending", save.call_args.args[2])

    async def test_winter_sanctuary_resolution_grants_snowflake_shards_once(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_-2", "winter_sanctuary_pending"]}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.grant_reward_once", return_value=True) as grant:
            result = await perform_world_action(42, "winter_resolve", choice="light_beacon")
        self.assertEqual(result["status"], "winter_resolved")
        self.assertEqual((result["xp"], result["credits"], result["item_quantity"]), (35, 25, 2))
        self.assertEqual(grant.call_args.args[1:4], ("winter_sanctuary_done", 35, 25))
        self.assertEqual(grant.call_args.kwargs["item"], "snowflake_shard")
        self.assertEqual(grant.call_args.kwargs["item_quantity"], 2)
        self.assertEqual(grant.call_args.kwargs["remove_flags"], ["winter_sanctuary_pending"])

    async def test_winter_sanctuary_rejects_invalid_choice_without_reward(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_-2", "winter_sanctuary_pending"]}
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value=progress
        ), patch("world_service.grant_reward_once") as grant:
            result = await perform_world_action(42, "winter_resolve", choice="claim_crown")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_winter_choice")
        grant.assert_not_called()

    async def test_winter_quest_start_and_completion_are_one_time(self):
        flags = ["world_pos_0_-2", "winter_sanctuary_done"]
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value={**PLAYER_PROGRESS, "flags": flags}
        ), patch("world_service.set_story_progress") as save:
            started = await perform_world_action(420, "winter_quest_start")
        self.assertEqual(started["status"], "winter_quest_started")
        self.assertIn("winter_quest_started", save.call_args.args[2])

        ready_flags = flags + ["winter_quest_started", "world_found_0_-4", "world_found_1_-4"]
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value={**PLAYER_PROGRESS, "flags": ready_flags}
        ), patch("world_service.grant_reward_once", return_value=True) as grant:
            completed = await perform_world_action(421, "winter_quest_turnin")
        self.assertEqual(completed["status"], "winter_quest_completed")
        self.assertEqual((completed["xp"], completed["credits"], completed["item_quantity"]), (80, 60, 3))
        self.assertEqual(grant.call_args.args[1:4], ("winter_quest_done", 80, 60))
        self.assertEqual(grant.call_args.kwargs["item"], "snowflake_shard")

    async def test_winter_quest_cannot_turn_in_before_both_signals(self):
        flags = ["world_pos_0_-2", "winter_sanctuary_done", "winter_quest_started", "world_found_0_-4"]
        with patch("world_service.winter_event_active", return_value=True), patch(
            "world_service.get_story_progress", return_value={**PLAYER_PROGRESS, "flags": flags}
        ), patch("world_service.grant_reward_once") as grant:
            result = await perform_world_action(422, "winter_quest_turnin")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_quest_steps_incomplete")
        grant.assert_not_called()

    async def test_winter_sanctuary_is_unavailable_outside_event_window(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_-2"]}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.get_story_progress", return_value=progress
        ):
            result = await perform_world_action(42, "winter_enter")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_event_inactive")


if __name__ == "__main__":
    unittest.main()


    async def test_winter_quest_can_be_turned_in_during_completion_grace(self):
        flags = [
            "world_pos_0_-2", "winter_sanctuary_done", "winter_quest_started",
            "world_found_0_-4", "world_found_1_-4",
        ]
        progress = {**PLAYER_PROGRESS, "flags": flags}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.grant_reward_once", return_value=True
        ) as grant:
            result = await perform_world_action(42, "winter_quest_turnin")
        self.assertEqual(result["status"], "winter_quest_completed")
        self.assertEqual((result["xp"], result["credits"], result["item_quantity"]), (80, 60, 3))
        grant.assert_called_once()

    async def test_new_winter_quest_cannot_be_started_during_completion_grace(self):
        progress = {**PLAYER_PROGRESS, "flags": ["world_pos_0_-2", "winter_sanctuary_done"]}
        with patch("world_service.winter_event_active", return_value=False), patch(
            "world_service.winter_event_completion_grace_active", return_value=True
        ), patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.set_story_progress"
        ) as save:
            result = await perform_world_action(42, "winter_quest_start")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "winter_event_inactive")
        save.assert_not_called()


    async def test_winter_daily_start_unlocks_chapter_and_persists_pending_flag(self):
        stage = {
            "title": "Эхо подо льдом",
            "intro": "Сигнал идёт из-под святилища.",
            "prompt": "Как поступить?",
            "choices": [{"id": "listen", "label": "Прислушаться"}],
        }
        progress = {
            "scene": 0,
            "flags": ["world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done"],
            "completed": False,
        }
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.winter_event_active", return_value=True
        ), patch("world_service.winter_campaign_pending_stage", return_value=None), patch(
            "world_service.winter_campaign_next_stage", return_value=(1, stage)
        ), patch("world_service.set_story_progress") as save:
            result = await perform_world_action(42, "winter_daily_start")
        self.assertEqual(result["status"], "winter_daily_started")
        self.assertEqual(result["day"], 1)
        self.assertIn("winter_daily_pending_01", save.call_args.args[2])

    async def test_winter_daily_choice_grants_reward_once_and_clears_pending(self):
        stage = {
            "title": "Эхо подо льдом",
            "choices": [
                {"id": "listen", "label": "Прислушаться", "result": "Голос дозорного отвечает."},
                {"id": "mark", "label": "Записать руны", "result": "Руны складываются в карту."},
            ],
            "xp": 35, "credits": 25, "shards": 1,
        }
        progress = {
            "scene": 0,
            "flags": ["world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
                      "winter_daily_pending_01"],
            "completed": False,
        }
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.winter_event_active", return_value=True
        ), patch("world_service.winter_campaign_pending_stage", return_value=(1, stage)), patch(
            "world_service.grant_reward_once", return_value=True
        ) as grant:
            result = await perform_world_action(42, "winter_daily_resolve", choice="listen")
        self.assertEqual(result["status"], "winter_daily_completed")
        self.assertEqual(result["message"], "Голос дозорного отвечает.")
        self.assertEqual(grant.call_args.args[1], "winter_daily_done_01")
        self.assertEqual(grant.call_args.kwargs["item"], "snowflake_shard")
        self.assertEqual(grant.call_args.kwargs["remove_flags"], ["winter_daily_pending_01"])


    async def test_winter_battle_chapter_starts_persistent_boss_encounter(self):
        stage = {
            "title": "Рассвет над Бездной",
            "choices": [{"id": "guard", "label": "Оставить врата под печатью", "result": "Ты готовишься к бою."}],
            "xp": 150, "credits": 120, "shards": 5,
        }
        progress = {
            "scene": 0,
            "flags": ["world_pos_0_-2", "winter_sanctuary_done", "winter_quest_done",
                      "winter_daily_pending_14"],
            "completed": False,
        }
        encounter = {"ok": True, "state": {"enemy": {"name": "Ледяной узурпатор"}}}
        with patch("world_service.get_story_progress", return_value=progress), patch(
            "world_service.winter_event_active", return_value=True
        ), patch("world_service.winter_campaign_pending_stage", return_value=(14, stage)), patch(
            "combat_service.start_world_encounter", new=AsyncMock(return_value=encounter)
        ) as start:
            result = await perform_world_action(42, "winter_daily_resolve", choice="guard")
        self.assertEqual(result["status"], "world_battle")
        self.assertEqual(result["battle_state"], encounter["state"])
        config = start.call_args.kwargs["enemy_config"]
        self.assertIn("winter_daily_done_14", config["extra_flags"])
        self.assertEqual(config["extra_items"], {"snowflake_shard": 5})
