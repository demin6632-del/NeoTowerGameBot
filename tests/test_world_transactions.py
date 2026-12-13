import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class WorldMovementTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "world.sqlite3"
        connection = sqlite3.connect(self.db_path)
        connection.executescript(
            """
            CREATE TABLE players (id INTEGER PRIMARY KEY);
            INSERT INTO players VALUES (42);
            CREATE TABLE story_progress (
                user_id INTEGER PRIMARY KEY,
                scene INTEGER NOT NULL DEFAULT 0,
                flags TEXT NOT NULL DEFAULT '[]',
                completed INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO story_progress VALUES (
                42, 2,
                '["help","quest_archive_started","world_pos_5_-3","world_looted_sunken_archive"]',
                0
            );
            """
        )
        connection.commit()
        connection.close()

        def connect_test_db():
            connection = sqlite3.connect(self.db_path, timeout=30)
            connection.row_factory = sqlite3.Row
            return connection

        self.connect_patch = patch("database.connect", side_effect=connect_test_db)
        self.connect_patch.start()
        self.addCleanup(self.connect_patch.stop)

    def tearDown(self):
        self.temp_dir.cleanup()

    def read_progress(self):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(
                "SELECT scene, flags, completed FROM story_progress WHERE user_id=42"
            ).fetchone()
        finally:
            connection.close()

    def test_move_updates_one_tile_and_preserves_other_progress(self):
        position = database.move_world_position(42, 5, -3, "east")
        self.assertEqual(position, {"x": 6, "y": -3})
        scene, raw_flags, completed = self.read_progress()
        flags = json.loads(raw_flags)
        self.assertEqual(scene, 2)
        self.assertEqual(completed, 0)
        self.assertIn("help", flags)
        self.assertIn("quest_archive_started", flags)
        self.assertIn("world_looted_sunken_archive", flags)
        self.assertIn("world_pos_6_-3", flags)
        self.assertNotIn("world_pos_5_-3", flags)

    def test_escort_follower_moves_one_tile_behind_and_arrives_at_destination(self):
        escort = "endless_job_active:marta:6:escort:6:-3:6:-3::0"
        position = "endless_escort_position:marta:6:5:-3"
        connection = sqlite3.connect(self.db_path)
        connection.execute("UPDATE story_progress SET flags=? WHERE user_id=42",
                           (json.dumps(["world_pos_5_-3", escort, position]),))
        connection.commit()
        connection.close()

        self.assertEqual(database.move_world_position(42, 5, -3, "east"), {"x": 6, "y": -3})
        flags = json.loads(self.read_progress()[1])
        self.assertIn("endless_escort_position:marta:6:5:-3", flags)
        self.assertNotIn("endless_escort_arrived:marta:6", flags)

        self.assertEqual(database.move_world_position(42, 6, -3, "north"), {"x": 6, "y": -4})
        flags = json.loads(self.read_progress()[1])
        self.assertIn("endless_escort_position:marta:6:6:-3", flags)
        self.assertIn("endless_escort_arrived:marta:6", flags)

    def test_locked_region_requires_its_quest_before_crossing(self):
        connection = sqlite3.connect(self.db_path)
        connection.execute("UPDATE story_progress SET flags=? WHERE user_id=42", (json.dumps(["world_pos_-2_0"]),))
        connection.commit()
        connection.close()
        self.assertIsNone(database.move_world_position(42, -2, 0, "west"))
        self.assertIn("world_pos_-2_0", json.loads(self.read_progress()[1]))

    def test_completed_quest_unlocks_region_and_discovery_is_persisted(self):
        connection = sqlite3.connect(self.db_path)
        connection.execute("UPDATE story_progress SET flags=? WHERE user_id=42", (json.dumps(["world_pos_-2_0", "quest_mire_done"]),))
        connection.commit()
        connection.close()
        position = database.move_world_position(42, -2, 0, "west")
        self.assertEqual(position, {"x": -3, "y": 0})
        flags = json.loads(self.read_progress()[1])
        self.assertIn("world_region_discovered_forgotten_mires", flags)

    def test_legacy_region_is_recorded_when_player_first_leaves_it(self):
        position = database.move_world_position(42, 5, -3, "west")
        self.assertEqual(position, {"x": 4, "y": -3})
        flags = json.loads(self.read_progress()[1])
        self.assertIn("world_region_discovered_sunfractured_frontier", flags)

    def test_stale_position_is_rejected_without_overwriting_progress(self):
        self.assertIsNone(database.move_world_position(42, 4, -3, "east"))
        self.assertEqual(self.read_progress()[1], '["help","quest_archive_started","world_pos_5_-3","world_looted_sunken_archive"]')

    def test_invalid_direction_and_boolean_coordinates_are_rejected(self):
        self.assertIsNone(database.move_world_position(42, 5, -3, "diagonal"))
        self.assertIsNone(database.move_world_position(42, True, -3, "east"))
        self.assertIn("world_pos_5_-3", json.loads(self.read_progress()[1]))

    def test_missing_progress_row_is_initialized_without_player_reset(self):
        connection = sqlite3.connect(self.db_path)
        connection.execute("INSERT INTO players VALUES (43)")
        connection.commit()
        connection.close()
        self.assertEqual(database.move_world_position(43, 0, 0, "north"), {"x": 0, "y": -1})


if __name__ == "__main__":
    unittest.main()
