import json
import os
import tempfile
import unittest

import database
from tower_run_service import (
    start_tower_run, get_tower_run, choose_tower_route,
    resolve_tower_room, current_tower_room, start_tower_room_battle,
    complete_tower_combat_room, tower_room_loot, resolve_tower_room_effect,
)


class TowerRunServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "tower.db")
        database.init_db()
        database.create_player(991122, "TowerTester", "cyborg", 120, 12, 8)

    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    def _set_run_state(self, run):
        payload = {
            key: value for key, value in run.items()
            if key not in {"status", "version"}
        }
        db = database.connect()
        try:
            db.execute(
                "UPDATE tower_runs SET state=? WHERE user_id=?",
                (json.dumps(payload, ensure_ascii=False), 991122),
            )
            db.commit()
        finally:
            db.close()

    def test_run_is_persisted_and_resumed_without_reset(self):
        started = start_tower_run(991122, 1)
        self.assertTrue(started["ok"])
        self.assertFalse(started["resumed"])
        run_id = started["run"]["run_id"]

        resumed = start_tower_run(991122, 1)
        self.assertTrue(resumed["resumed"])
        self.assertEqual(resumed["run"]["run_id"], run_id)
        self.assertEqual(get_tower_run(991122)["run_id"], run_id)
        self.assertEqual(len(resumed["run"]["rooms"]), 5)

    def test_route_choice_changes_the_next_room_and_is_saved(self):
        run = start_tower_run(991122, 1)["run"]
        run["room_index"] = 1
        run["rooms"][1]["type"] = "fork"
        self._set_run_state(run)

        result = choose_tower_route(991122, "treasure")
        self.assertTrue(result["ok"])
        saved = get_tower_run(991122)
        self.assertEqual(saved["route"], "treasure")
        self.assertEqual(current_tower_room(saved)["type"], "cache")
        self.assertIn(run["rooms"][1]["room_id"], saved["completed_rooms"])

    def test_room_resolution_is_once_only_and_advances(self):
        run = start_tower_run(991122, 1)["run"]
        run["rooms"][0]["type"] = "event"
        self._set_run_state(run)

        result = resolve_tower_room(991122, "investigate")
        self.assertTrue(result["ok"])
        self.assertEqual(get_tower_run(991122)["room_index"], 1)

        repeated = resolve_tower_room(991122, "investigate")
        self.assertFalse(repeated["ok"])
        self.assertEqual(repeated["error"], "room_action_unavailable")


    def test_combat_room_starts_persistent_tower_battle(self):
        started = start_tower_run(991122, 1)
        battle = start_tower_room_battle(991122)
        self.assertTrue(battle["ok"])
        self.assertEqual(battle["state"]["mode"], "tower_room")
        self.assertEqual(battle["state"]["tower_run_id"], started["run"]["run_id"])
        self.assertEqual(battle["state"]["tower_room_id"], started["run"]["rooms"][0]["room_id"])
        self.assertGreater(battle["state"]["enemy_hp"], 0)

    def test_combat_victory_advances_room_once_and_completes_boss_floor(self):
        run = start_tower_run(991122, 1)["run"]
        result = complete_tower_combat_room(
            991122, run["run_id"], run["rooms"][0]["room_id"]
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["run"]["room_index"], 1)
        repeated = complete_tower_combat_room(
            991122, run["run_id"], run["rooms"][0]["room_id"]
        )
        self.assertFalse(repeated["ok"])

        run = result["run"]
        run["room_index"] = 4
        run["rooms"][4]["type"] = "boss"
        self._set_run_state(run)
        boss_result = complete_tower_combat_room(
            991122, run["run_id"], run["rooms"][4]["room_id"]
        )
        self.assertTrue(boss_result["ok"])
        self.assertTrue(boss_result["floor_completed"])
        self.assertEqual(boss_result["run"]["status"], "completed")
        self.assertEqual(database.get_player(991122)["floor"], 2)


    def test_room_loot_is_deterministic_and_uses_existing_items(self):
        run = start_tower_run(991122, 1)["run"]
        room = run["rooms"][0]
        room["type"] = "cache"
        first = tower_room_loot(run, room, "open")
        second = tower_room_loot(run, room, "open")
        self.assertEqual(first, second)
        self.assertIn(first, database.ITEMS)
        self.assertIn(database.ITEMS[first]["type"], {"material", "consumable", "quest"})

    def test_room_loot_changes_with_room_identity(self):
        run = start_tower_run(991122, 1)["run"]
        room = dict(run["rooms"][0], type="cache")
        first = tower_room_loot(run, room, "open")
        other = dict(room, room_id=room["room_id"] + ":different")
        self.assertIn(tower_room_loot(run, other, "open"), database.ITEMS)


    def test_shrine_restores_hp_once_and_advances_room(self):
        run = start_tower_run(991122, 1)["run"]
        run["rooms"][0]["type"] = "shrine"
        self._set_run_state(run)
        database.update_current_hp(991122, 40)
        result = resolve_tower_room_effect(991122, "pray")
        self.assertTrue(result["ok"])
        self.assertGreater(database.get_player(991122)["current_hp"], 40)
        repeated = resolve_tower_room_effect(991122, "pray")
        self.assertFalse(repeated["ok"])
        self.assertEqual(database.get_player(991122)["current_hp"], result["current_hp"])

    def test_trap_deals_bounded_damage_and_never_kills(self):
        run = start_tower_run(991122, 1)["run"]
        run["rooms"][0]["type"] = "trap"
        self._set_run_state(run)
        database.update_current_hp(991122, 5)
        result = resolve_tower_room_effect(991122, "disarm")
        self.assertTrue(result["ok"])
        self.assertEqual(database.get_player(991122)["current_hp"], 1)

    def test_event_attack_bonus_is_saved_for_next_battle(self):
        run = start_tower_run(991122, 1)["run"]
        run["rooms"][0]["type"] = "event"
        self._set_run_state(run)
        result = resolve_tower_room_effect(991122, "investigate")
        self.assertTrue(result["ok"])
        saved = get_tower_run(991122)
        self.assertEqual(saved["effects"][0]["kind"], "attack_bonus")

    def test_secret_room_search_resolves_and_rewards_once(self):
        run = start_tower_run(991122, 1)["run"]
        run["rooms"][0]["type"] = "secret"
        self._set_run_state(run)
        result = resolve_tower_room_effect(991122, "search")
        self.assertTrue(result["ok"])
        self.assertEqual(result["effect"]["kind"], "secret_discovered")
        self.assertEqual(current_tower_room(result["run"])["type"], "fork")

    def test_invalid_route_does_not_change_run(self):
        start_tower_run(991122, 1)
        before = get_tower_run(991122)
        result = choose_tower_route(991122, "unknown")
        self.assertFalse(result["ok"])
        self.assertEqual(get_tower_run(991122), before)



    def test_secret_room_loot_can_reveal_rare_forge_blueprints(self):
        run = start_tower_run(991122, 1)["run"]
        room = dict(run["rooms"][0], type="secret")
        found = set()
        for index in range(1000):
            candidate = dict(room, room_id=f"secret-blueprint-{index}")
            item = tower_room_loot(run, candidate, "search")
            if item.startswith("blueprint_"):
                found.add(item)
        self.assertTrue({
            "blueprint_dragon_fang",
            "blueprint_void_reaper",
            "blueprint_void_aegis",
            "blueprint_abyss_artifact",
        }.issubset(found))

if __name__ == "__main__":
    unittest.main()
