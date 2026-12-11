import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import database
from database import init_db
from regional_world_service import get_regional_world_state


class RegionalWorldStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "regional.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
        for item in self.patches:
            item.start()
        init_db()
        now = int(time.time())
        self.event_id = datetime.fromtimestamp(now, timezone.utc).strftime("%G-W%V")
        db = database.connect()
        db.execute(
            """INSERT INTO world_events
               (event_id,region_id,name,target_score,current_score,status,starts_at,ends_at,settled_at)
               VALUES(?,?,?,?,?,?,?,?,NULL)""",
            (self.event_id, "ashlands", "Пепельный разлом", 100, 10, "active", now - 60, now + 3600),
        )
        db.commit()
        db.close()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_active_event_changes_only_its_region(self):
        state = get_regional_world_state("ashen_reach")
        self.assertEqual(state["status"], "surging")
        self.assertEqual(state["hazard_delta"], 10)
        self.assertTrue(state["event_active_here"])
        untouched = get_regional_world_state("northern_wastes")
        self.assertEqual(untouched["status"], "quiet")
        self.assertEqual(untouched["hazard_delta"], 0)

    def test_progress_eases_threat_near_completion(self):
        db = database.connect()
        db.execute("UPDATE world_events SET current_score=80 WHERE event_id=?", (self.event_id,))
        db.commit()
        db.close()
        state = get_regional_world_state("ashen_reach")
        self.assertEqual(state["status"], "turning")
        self.assertEqual(state["hazard_delta"], -5)
        self.assertEqual(state["loot_bonus_percent"], 5)

    def test_completed_event_leaves_a_positive_consequence(self):
        db = database.connect()
        db.execute("UPDATE world_events SET current_score=100,status='completed' WHERE event_id=?", (self.event_id,))
        db.commit()
        db.close()
        state = get_regional_world_state("ashen_reach")
        self.assertEqual(state["status"], "stabilized")
        self.assertEqual(state["hazard_delta"], -10)
        self.assertEqual(state["loot_bonus_percent"], 10)

    def test_expired_event_leaves_a_dangerous_consequence(self):
        db = database.connect()
        db.execute("UPDATE world_events SET status='expired' WHERE event_id=?", (self.event_id,))
        db.commit()
        db.close()
        state = get_regional_world_state("ashen_reach")
        self.assertEqual(state["status"], "scarred")
        self.assertEqual(state["hazard_delta"], 10)
        self.assertEqual(state["loot_bonus_percent"], 5)


if __name__ == "__main__":
    unittest.main()
