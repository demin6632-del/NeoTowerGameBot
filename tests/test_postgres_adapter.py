import unittest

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


if __name__ == "__main__":
    unittest.main()
