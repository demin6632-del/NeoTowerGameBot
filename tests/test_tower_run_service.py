import json
import os
import tempfile
import unittest

import database
from tower_run_service import (
    start_tower_run, get_tower_run, choose_tower_route,
    resolve_tower_room, current_tower_room,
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

    def test_invalid_route_does_not_change_run(self):
        start_tower_run(991122, 1)
        before = get_tower_run(991122)
        result = choose_tower_route(991122, "unknown")
        self.assertFalse(result["ok"])
        self.assertEqual(get_tower_run(991122), before)


if __name__ == "__main__":
    unittest.main()
