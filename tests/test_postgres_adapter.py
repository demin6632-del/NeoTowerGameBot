import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
from database import _adapt_sql


class PostgresSqlAdapterTests(unittest.TestCase):
    def test_qmark_placeholders_are_converted(self):
        self.assertEqual(
            _adapt_sql("SELECT * FROM players WHERE id=?"),
            "SELECT * FROM players WHERE id=%s",
        )

    def test_begin_immediate_becomes_postgres_begin(self):
        self.assertEqual(_adapt_sql("BEGIN IMMEDIATE"), "BEGIN")

    def test_insert_or_ignore_becomes_postgres_conflict_clause(self):
        query = "INSERT OR IGNORE INTO players (id,name) VALUES(?,?)"
        self.assertEqual(
            _adapt_sql(query),
            "INSERT INTO players (id,name) VALUES(%s,%s) ON CONFLICT DO NOTHING",
        )

    def test_upsert_syntax_remains_compatible(self):
        query = (
            "INSERT INTO story_progress(user_id, scene) VALUES(?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET scene=excluded.scene"
        )
        self.assertEqual(
            _adapt_sql(query),
            "INSERT INTO story_progress(user_id, scene) VALUES(%s,%s) "
            "ON CONFLICT(user_id) DO UPDATE SET scene=excluded.scene",
        )

    def test_sqlite_progress_is_copied_only_when_neon_has_no_players(self):
        class FakeCursor:
            def __init__(self, rows=None, row=None):
                self.rows = rows or []
                self.row = row

            def fetchall(self):
                return self.rows

            def fetchone(self):
                return self.row

        class FakePostgres:
            def __init__(self, player_count):
                self.player_count = player_count
                self.inserts = []

            def execute(self, query, params=()):
                if "COUNT(*) AS count FROM players" in query:
                    return FakeCursor(row={"count": self.player_count})
                if "information_schema.columns" in query:
                    table = params[0]
                    columns = {"players": ["id", "name"]}
                    return FakeCursor(rows=[
                        {"column_name": column}
                        for column in columns.get(table, [])
                    ])
                if query.startswith("INSERT INTO"):
                    self.inserts.append((query, params))
                    return FakeCursor()
                raise AssertionError("Unexpected query: " + query)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "neotower.db"
            source = sqlite3.connect(path)
            source.execute("CREATE TABLE players (id INTEGER PRIMARY KEY, name TEXT)")
            source.execute("INSERT INTO players (id, name) VALUES (42, 'Hero')")
            source.commit()
            source.close()

            empty_neon = FakePostgres(player_count=0)
            with patch.object(database, "DATABASE_URL", "postgresql://test"), patch.object(
                database, "DATABASE", str(path)
            ):
                database._migrate_sqlite_progress(empty_neon)
            self.assertEqual(len(empty_neon.inserts), 1)
            self.assertEqual(empty_neon.inserts[0][1], (42, "Hero"))

            populated_neon = FakePostgres(player_count=1)
            with patch.object(database, "DATABASE_URL", "postgresql://test"), patch.object(
                database, "DATABASE", str(path)
            ):
                database._migrate_sqlite_progress(populated_neon)
            self.assertEqual(populated_neon.inserts, [])


if __name__ == "__main__":
    unittest.main()
