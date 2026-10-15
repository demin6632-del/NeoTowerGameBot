import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class DatabaseDiagnosticsTests(unittest.TestCase):
    def test_sqlite_diagnostics_reports_backend_and_table_counts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = str(Path(temp_dir) / "test.db")
            with patch.object(database, "DATABASE", database_path), patch.object(database, "DATABASE_URL", None):
                database.init_db()
                result = database.database_diagnostics()

        self.assertEqual(result["backend"], "sqlite")
        self.assertTrue(result["connected"])
        self.assertEqual(result["tables"], {
            "players": 0,
            "story_progress": 0,
            "battle_sessions": 0,
            "daily_rewards": 0,
        })
        self.assertNotIn("url", result)
        self.assertNotIn("connection_string", result)


if __name__ == "__main__":
    unittest.main()
