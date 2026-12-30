import json
import os
import re
import sqlite3
import time

import psycopg
from psycopg.rows import dict_row

from inventory import ITEMS

# Set DATABASE_URL in Render to the Neon pooled PostgreSQL connection string.
# SQLite remains available for local development when DATABASE_URL is not set.
DATABASE_URL = os.getenv("DATABASE_URL")
DATABASE = os.getenv("DATABASE_PATH", "neotower.db")


def _adapt_sql(query):
    """Keep the existing database API while adapting its small SQLite SQL subset."""
    query = query.replace("?", "%s")
    query = re.sub(r"^\s*BEGIN IMMEDIATE\s*$", "BEGIN", query, flags=re.IGNORECASE)
    if re.match(r"^\s*INSERT OR IGNORE INTO\b", query, flags=re.IGNORECASE):
        query = re.sub(r"INSERT OR IGNORE INTO", "INSERT INTO", query, count=1, flags=re.IGNORECASE)
        query = re.sub(
            r"(INSERT INTO\s+\w+\s*\([\s\S]*?\)\s*VALUES\s*\([\s\S]*?\))",
            r"\1 ON CONFLICT DO NOTHING",
            query,
            count=1,
            flags=re.IGNORECASE,
        )
    return query


class _PostgresCursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, query, params=()):
        self._cursor.execute(_adapt_sql(query), params)
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def rowcount(self):
        return self._cursor.rowcount


class _PostgresConnection:
    """Compatibility adapter so gameplay code can keep its current db.execute API."""
    def __init__(self, connection):
        self._connection = connection
        self._transaction = None

    def execute(self, query, params=()):
        cursor = self._connection.cursor()
        cursor.execute(_adapt_sql(query), params)
        return cursor

    def cursor(self):
        return _PostgresCursor(self._connection.cursor())

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()

    def __enter__(self):
        self._transaction = self._connection.transaction()
        self._transaction.__enter__()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return self._transaction.__exit__(exc_type, exc_value, traceback)
        finally:
            self._transaction = None


def connect():
    if DATABASE_URL:
        # Neon requires TLS; a supplied sslmode in DATABASE_URL is respected by libpq.
        connection = psycopg.connect(
            DATABASE_URL,
            sslmode=os.getenv("PGSSLMODE", "require"),
            connect_timeout=10,
            row_factory=dict_row,
        )
        return _PostgresConnection(connection)

    db = sqlite3.connect(DATABASE, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db



def consume_shared_rate_limit(identity, scope, window_seconds, limit, now=None):
    """Atomically consume one shared fixed-window rate-limit slot.

    PostgreSQL and SQLite use the same UPSERT/RETURNING contract. The caller
    controls whether this database-backed limiter is enabled; local throttling
    remains the default to avoid adding a database write to every API request.
    """
    now = int(time.time() if now is None else now)
    window_seconds = max(1, int(window_seconds))
    limit = max(1, int(limit))
    db = connect()
    try:
        row = db.execute(
            """INSERT INTO shared_rate_limit_buckets
                   (identity, scope, window_started_at, request_count, expires_at)
               VALUES(?,?,?,1,?)
               ON CONFLICT(identity, scope) DO UPDATE SET
                   window_started_at = CASE
                       WHEN shared_rate_limit_buckets.window_started_at <= ?
                       THEN excluded.window_started_at
                       ELSE shared_rate_limit_buckets.window_started_at
                   END,
                   request_count = CASE
                       WHEN shared_rate_limit_buckets.window_started_at <= ?
                       THEN 1
                       ELSE shared_rate_limit_buckets.request_count + 1
                   END,
                   expires_at = CASE
                       WHEN shared_rate_limit_buckets.window_started_at <= ?
                       THEN excluded.expires_at
                       ELSE shared_rate_limit_buckets.expires_at
                   END
               RETURNING window_started_at, request_count""",
            (str(identity), str(scope), now, now + window_seconds + 600,
             now - window_seconds, now - window_seconds, now - window_seconds),
        ).fetchone()
        if now % 100 == 0:
            db.execute(
                "DELETE FROM shared_rate_limit_buckets WHERE expires_at < ?",
                (now,),
            )
        db.commit()
        retry_after = max(1, int(row["window_started_at"]) + window_seconds - now)
        allowed = int(row["request_count"]) <= limit
        return {"allowed": allowed, "retry_after": retry_after}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _migrate_sqlite_progress(db):
    """Copy local progress once when Neon is empty; never overwrite Neon data."""
    if not DATABASE_URL or not os.path.isfile(DATABASE):
        return

    source = sqlite3.connect(DATABASE)
    source.row_factory = sqlite3.Row
    try:
        tables = {
            row["name"]
            for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "players" not in tables or source.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 0:
            return

        target_count = db.execute("SELECT COUNT(*) AS count FROM players").fetchone()["count"]
        if target_count:
            return

        # Parent/player records first, then dependent per-player state.
        for table in ("players", "battle_sessions", "daily_rewards", "story_progress"):
            if table not in tables:
                continue
            source_columns = [
                row["name"] for row in source.execute(f"PRAGMA table_info({table})").fetchall()
            ]
            target_columns = {
                row["column_name"]
                for row in db.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema=current_schema() AND table_name=?",
                    (table,),
                ).fetchall()
            }
            columns = [name for name in source_columns if name in target_columns]
            if not columns:
                continue
            quoted_columns = ", ".join(columns)
            placeholders = ", ".join("?" for _ in columns)
            rows = source.execute(f"SELECT {quoted_columns} FROM {table}").fetchall()
            for row in rows:
                db.execute(
                    f"INSERT INTO {table} ({quoted_columns}) VALUES ({placeholders}) "
                    "ON CONFLICT DO NOTHING",
                    tuple(row[column] for column in columns),
                )
    finally:
        source.close()

def init_db():
    db = connect()
    cursor = db.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS shared_rate_limit_buckets(
        identity TEXT NOT NULL,
        scope TEXT NOT NULL,
        window_started_at INTEGER NOT NULL,
        request_count INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        PRIMARY KEY(identity, scope)
    )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_shared_rate_limit_expiry "
        "ON shared_rate_limit_buckets(expires_at)"
    )
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS players(
        id INTEGER PRIMARY KEY,
        name TEXT,
        hero TEXT,
        hp INTEGER,
        damage INTEGER,
        armor INTEGER,
        level INTEGER,
        xp INTEGER,
        floor INTEGER,
        credits INTEGER,
        inventory TEXT,
        equipment TEXT
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS battle_sessions(        user_id INTEGER PRIMARY KEY,
        state TEXT NOT NULL,
        updated_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS battle_action_requests(
        user_id BIGINT NOT NULL,
        request_id TEXT NOT NULL,
        status TEXT NOT NULL,
        response TEXT,
        created_at INTEGER NOT NULL,
        PRIMARY KEY(user_id, request_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_battle_action_requests_created ON battle_action_requests(created_at)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS battle_rewards(
        battle_id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        floor INTEGER NOT NULL,
        created_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS daily_rewards(
        user_id INTEGER PRIMARY KEY,
        day_key TEXT NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS promo_codes(
        code TEXT PRIMARY KEY,
        credits INTEGER NOT NULL DEFAULT 0,
        xp INTEGER NOT NULL DEFAULT 0,
        max_uses INTEGER NOT NULL,
        uses INTEGER NOT NULL DEFAULT 0,
        expires_at INTEGER,
        created_by INTEGER NOT NULL,
        created_at INTEGER NOT NULL
    )
    """)
    if DATABASE_URL:
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name='promo_codes' AND table_schema=current_schema()")
        promo_columns = {row["column_name"] for row in cursor.fetchall()}
    else:
        cursor.execute("PRAGMA table_info(promo_codes)")
        promo_columns = {row["name"] for row in cursor.fetchall()}
    if "reward_item" not in promo_columns:
        cursor.execute("ALTER TABLE promo_codes ADD COLUMN reward_item TEXT")
    if "reward_quantity" not in promo_columns:
        cursor.execute("ALTER TABLE promo_codes ADD COLUMN reward_quantity INTEGER NOT NULL DEFAULT 1")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS promo_redemptions(
        code TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        redeemed_at INTEGER NOT NULL,
        PRIMARY KEY(code,user_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_promo_redemptions_user ON promo_redemptions(user_id)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS player_feedback(
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        username TEXT,
        player_name TEXT,
        category TEXT NOT NULL,
        message TEXT NOT NULL,
        created_at INTEGER NOT NULL
    )
    """)
    if DATABASE_URL:
        cursor.execute("CREATE SEQUENCE IF NOT EXISTS player_feedback_id_seq")
        cursor.execute("ALTER TABLE player_feedback ALTER COLUMN id SET DEFAULT nextval('player_feedback_id_seq')")
        cursor.execute("SELECT setval('player_feedback_id_seq', COALESCE((SELECT MAX(id) FROM player_feedback), 0) + 1, false)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS feedback_moderation(
        user_id INTEGER PRIMARY KEY,
        violations INTEGER NOT NULL DEFAULT 0,
        is_banned INTEGER NOT NULL DEFAULT 0,
        ban_reason TEXT,
        updated_at INTEGER NOT NULL DEFAULT 0
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS feedback_appeals(
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        message TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open',
        created_at INTEGER NOT NULL
    )
    """)
    if DATABASE_URL:
        cursor.execute("CREATE SEQUENCE IF NOT EXISTS feedback_appeals_id_seq")
        cursor.execute("ALTER TABLE feedback_appeals ALTER COLUMN id SET DEFAULT nextval('feedback_appeals_id_seq')")
        cursor.execute("SELECT setval('feedback_appeals_id_seq', COALESCE((SELECT MAX(id) FROM feedback_appeals), 0) + 1, false)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_group_config(
        id INTEGER PRIMARY KEY,
        chat_id BIGINT NOT NULL,
        configured_by BIGINT NOT NULL,
        created_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_group_topic_config(
        chat_id BIGINT PRIMARY KEY,
        thread_id BIGINT NOT NULL,
        updated_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_group_moderation(
        chat_id BIGINT NOT NULL,
        user_id BIGINT NOT NULL,
        strikes INTEGER NOT NULL DEFAULT 0,
        muted_until INTEGER NOT NULL DEFAULT 0,
        banned_until INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY(chat_id,user_id)
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_group_processed_messages(
        chat_id BIGINT NOT NULL,
        message_id BIGINT NOT NULL,
        created_at INTEGER NOT NULL,
        PRIMARY KEY(chat_id,message_id)
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_test_progress(
        user_id BIGINT PRIMARY KEY,
        battles INTEGER NOT NULL DEFAULT 0,
        searches INTEGER NOT NULL DEFAULT 0,
        feedbacks INTEGER NOT NULL DEFAULT 0,
        active_days INTEGER NOT NULL DEFAULT 0,
        last_active_day TEXT NOT NULL DEFAULT ''
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_testers(
        user_id BIGINT PRIMARY KEY,
        chat_id BIGINT NOT NULL,
        joined_at INTEGER NOT NULL,
        active INTEGER NOT NULL DEFAULT 1
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_test_reward_claims(
        user_id BIGINT NOT NULL,
        reward_id TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        PRIMARY KEY(user_id,reward_id)
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alpha_group_appeals(
        id INTEGER PRIMARY KEY,
        chat_id BIGINT NOT NULL,
        user_id BIGINT NOT NULL,
        username TEXT,
        message TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open',
        created_at INTEGER NOT NULL,
        reviewed_at INTEGER
    )
    """)
    if DATABASE_URL:
        cursor.execute("CREATE SEQUENCE IF NOT EXISTS alpha_group_appeals_id_seq")
        cursor.execute("ALTER TABLE alpha_group_appeals ALTER COLUMN id SET DEFAULT nextval('alpha_group_appeals_id_seq')")
        cursor.execute("SELECT setval('alpha_group_appeals_id_seq', COALESCE((SELECT MAX(id) FROM alpha_group_appeals), 0) + 1, false)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS player_avatars(
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        image_data BYTEA NOT NULL,
        mime_type TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        rejection_reason TEXT,
        is_active INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL,
        reviewed_at INTEGER
    )
    """)
    if DATABASE_URL:
        cursor.execute("CREATE SEQUENCE IF NOT EXISTS player_avatars_id_seq")
        cursor.execute("ALTER TABLE player_avatars ALTER COLUMN id SET DEFAULT nextval('player_avatars_id_seq')")
        cursor.execute("SELECT setval('player_avatars_id_seq', COALESCE((SELECT MAX(id) FROM player_avatars), 0) + 1, false)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS story_progress(
        user_id INTEGER PRIMARY KEY,
        scene INTEGER NOT NULL DEFAULT 0,
        flags TEXT NOT NULL DEFAULT '[]',
        completed INTEGER NOT NULL DEFAULT 0
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guilds(
        guild_id TEXT PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        leader_id INTEGER NOT NULL,
        created_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_upgrades(
        guild_id TEXT NOT NULL,
        upgrade_id TEXT NOT NULL,
        level INTEGER NOT NULL DEFAULT 1,
        purchased_at INTEGER NOT NULL,
        PRIMARY KEY(guild_id, upgrade_id)
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_contracts(
        guild_id TEXT NOT NULL,
        contract_id TEXT NOT NULL,
        period_key TEXT NOT NULL,
        progress INTEGER NOT NULL DEFAULT 0,
        completed_at INTEGER,
        PRIMARY KEY(guild_id, contract_id, period_key)
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_members(
        user_id INTEGER PRIMARY KEY,
        guild_id TEXT NOT NULL,
        role TEXT NOT NULL,
        joined_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_messages(
        message_id TEXT PRIMARY KEY,
        guild_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        message TEXT NOT NULL,
        created_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS trade_offers(
        offer_id TEXT PRIMARY KEY,
        seller_id INTEGER NOT NULL,
        buyer_id INTEGER,
        item_id TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS coop_battles(
        battle_id TEXT PRIMARY KEY,
        guild_id TEXT NOT NULL,
        floor INTEGER NOT NULL,
        enemy_hp INTEGER NOT NULL,
        max_hp INTEGER NOT NULL,
        status TEXT NOT NULL,
        participants TEXT NOT NULL,
        updated_at INTEGER NOT NULL
    )
    """)

    # Independent parties are separate from guild membership.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS player_parties(
        party_id TEXT PRIMARY KEY,
        leader_id INTEGER NOT NULL,
        invite_code TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL DEFAULT 'forming',
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS party_members(
        party_id TEXT NOT NULL,
        user_id INTEGER NOT NULL UNIQUE,
        role TEXT NOT NULL DEFAULT 'member',
        joined_at INTEGER NOT NULL,
        PRIMARY KEY(party_id,user_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_party_members_party ON party_members(party_id)")
    # Public matchmaking queue; rows are retained after a match for idempotent status checks.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS matchmaking_queue(
        user_id INTEGER PRIMARY KEY,
        difficulty TEXT NOT NULL,
        region TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'waiting',
        queued_at INTEGER NOT NULL,
        match_id TEXT,
        party_id TEXT
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_matchmaking_queue_search ON matchmaking_queue(status,difficulty,region,queued_at)")
    # Player friendship and private-message data; independent of guild/party membership.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS player_friendships(
        user_low INTEGER NOT NULL,
        user_high INTEGER NOT NULL,
        requested_by INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY(user_low,user_high),
        CHECK(user_low < user_high)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_friendships_high_status ON player_friendships(user_high,status)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS player_messages(
        message_id TEXT PRIMARY KEY,
        sender_id INTEGER NOT NULL,
        recipient_id INTEGER NOT NULL,
        body TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        read_at INTEGER
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_player_messages_pair ON player_messages(sender_id,recipient_id,created_at)")

    # Independent party expeditions and idempotent personal rewards.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS party_expeditions(
        expedition_id TEXT PRIMARY KEY,
        party_id TEXT NOT NULL,
        status TEXT NOT NULL,
        stage INTEGER NOT NULL DEFAULT 0,
        participants TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT '{}',
        enemy_hp INTEGER NOT NULL DEFAULT 0,
        max_hp INTEGER NOT NULL DEFAULT 0,
        difficulty TEXT NOT NULL DEFAULT 'normal',
        region TEXT NOT NULL DEFAULT 'ashlands',
        updated_at INTEGER NOT NULL,
        completed_at INTEGER
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_party_expeditions_party ON party_expeditions(party_id,status,updated_at)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS party_expedition_rewards(
        expedition_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        credits INTEGER NOT NULL,
        xp INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        PRIMARY KEY(expedition_id,user_id)
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS pvp_duels(
        duel_id TEXT PRIMARY KEY,
        challenger_id INTEGER NOT NULL,
        opponent_id INTEGER NOT NULL,
        status TEXT NOT NULL,
        state TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_pvp_duels_challenger ON pvp_duels(challenger_id,status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_pvp_duels_opponent ON pvp_duels(opponent_id,status)")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_territories(
        territory_id TEXT PRIMARY KEY,
        owner_guild_id TEXT,
        updated_at INTEGER NOT NULL DEFAULT 0
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_wars(
        war_id TEXT PRIMARY KEY,
        territory_id TEXT NOT NULL,
        attacker_guild_id TEXT NOT NULL,
        defender_guild_id TEXT NOT NULL,
        status TEXT NOT NULL,
        attacker_score INTEGER NOT NULL DEFAULT 0,
        defender_score INTEGER NOT NULL DEFAULT 0,
        winner_guild_id TEXT,
        created_at INTEGER NOT NULL,
        ends_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_war_actions(
        war_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        guild_id TEXT NOT NULL,
        score INTEGER NOT NULL,
        acted_at INTEGER NOT NULL,
        PRIMARY KEY(war_id,user_id)
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_season_scores(
        season_key TEXT NOT NULL,
        guild_id TEXT NOT NULL,
        points INTEGER NOT NULL DEFAULT 0,
        territory_wins INTEGER NOT NULL DEFAULT 0,
        territory_defenses INTEGER NOT NULL DEFAULT 0,
        contributions INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(season_key,guild_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_guild_season_scores_rank ON guild_season_scores(season_key,points DESC)")
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_season_settlements(
        season_key TEXT PRIMARY KEY,
        settled_at INTEGER NOT NULL,
        participant_count INTEGER NOT NULL DEFAULT 0
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_season_rewards(
        season_key TEXT NOT NULL,
        guild_id TEXT NOT NULL,
        rank INTEGER NOT NULL,
        treasury_reward INTEGER NOT NULL,
        xp_reward INTEGER NOT NULL,
        settled_at INTEGER NOT NULL,
        PRIMARY KEY(season_key,guild_id)
    )
    """)
    for territory_id in ("ashlands","sunken","solar","frost","rift"):
        cursor.execute("INSERT INTO guild_territories(territory_id,owner_guild_id,updated_at) VALUES(?,NULL,0) ON CONFLICT(territory_id) DO NOTHING",(territory_id,))

    # Additive storage for the cross-guild weekly world boss.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS world_boss_events(
        event_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        max_hp INTEGER NOT NULL,
        current_hp INTEGER NOT NULL,
        status TEXT NOT NULL,
        starts_at INTEGER NOT NULL,
        ends_at INTEGER NOT NULL,
        settled_at INTEGER
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS world_boss_actions(
        event_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        guild_id TEXT,
        damage INTEGER NOT NULL,
        attacked_at INTEGER NOT NULL,
        PRIMARY KEY(event_id,user_id)    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS world_boss_rewards(
        event_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        credits INTEGER NOT NULL,
        xp INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        PRIMARY KEY(event_id,user_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_world_boss_actions_guild ON world_boss_actions(event_id,guild_id)")

    # Additive storage for rotating cross-guild regional world events.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS world_events(
        event_id TEXT PRIMARY KEY,
        region_id TEXT NOT NULL,
        name TEXT NOT NULL,
        target_score INTEGER NOT NULL,
        current_score INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL,
        starts_at INTEGER NOT NULL,
        ends_at INTEGER NOT NULL,
        settled_at INTEGER
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS world_event_actions(
        event_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        guild_id TEXT,
        score INTEGER NOT NULL,
        acted_at INTEGER NOT NULL,
        PRIMARY KEY(event_id,user_id)
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS world_event_rewards(
        event_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        credits INTEGER NOT NULL,
        xp INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        PRIMARY KEY(event_id,user_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_world_event_actions_guild ON world_event_actions(event_id,guild_id)")


    # Additive storage for persistent multi-stage guild expeditions.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guild_expeditions(
        expedition_id TEXT PRIMARY KEY,
        guild_id TEXT NOT NULL,
        status TEXT NOT NULL,
        stage INTEGER NOT NULL DEFAULT 0,
        participants TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT '{}',
        enemy_hp INTEGER NOT NULL DEFAULT 0,
        max_hp INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL,
        completed_at INTEGER
    )
    """)

    # Additive guild progression migration; existing guilds start at level 1.
    if DATABASE_URL:
        guild_columns = {
            row["column_name"]
            for row in cursor.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'guilds'"
            ).fetchall()
        }
    else:
        guild_columns = {row["name"] for row in cursor.execute("PRAGMA table_info(guilds)").fetchall()}
    if "level" not in guild_columns:
        cursor.execute("ALTER TABLE guilds ADD COLUMN level INTEGER NOT NULL DEFAULT 1")
    if "guild_xp" not in guild_columns:
        cursor.execute("ALTER TABLE guilds ADD COLUMN guild_xp INTEGER NOT NULL DEFAULT 0")
    if "treasury" not in guild_columns:
        cursor.execute("ALTER TABLE guilds ADD COLUMN treasury INTEGER NOT NULL DEFAULT 0")

    # Telegram user IDs are 64-bit. PostgreSQL INTEGER is only 32-bit and
    # rejects real Telegram accounts (typically around 10 digits), which made
    # character creation fail before the player could enter the game.
    if DATABASE_URL:
        player_id_type = cursor.execute(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = 'players' "
            "AND column_name = 'id'"
        ).fetchone()
        if player_id_type and player_id_type["data_type"] == "integer":
            cursor.execute("ALTER TABLE players ALTER COLUMN id TYPE BIGINT")

        user_id_columns = cursor.execute(
            "SELECT table_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND column_name = 'user_id' "
            "AND data_type = 'integer'"
        ).fetchall()
        for row in user_id_columns:
            table_name = row["table_name"]
            if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table_name):
                cursor.execute(f'ALTER TABLE "{table_name}" ALTER COLUMN user_id TYPE BIGINT')

    # Migrate existing databases without deleting player progress.
    if DATABASE_URL:
        columns = {
            row["column_name"]
            for row in cursor.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'players'"
            ).fetchall()
        }
    else:
        columns = {row["name"] for row in cursor.execute("PRAGMA table_info(players)").fetchall()}
    if "tower_cleared" not in columns:
        cursor.execute("ALTER TABLE players ADD COLUMN tower_cleared INTEGER NOT NULL DEFAULT 0")
    if "current_hp" not in columns:
        cursor.execute("ALTER TABLE players ADD COLUMN current_hp INTEGER NOT NULL DEFAULT 0")
        cursor.execute("UPDATE players SET current_hp=hp WHERE hp>0")
    if DATABASE_URL:
        _migrate_sqlite_progress(db)

    # Automatically remove legacy avatar history for every player on startup.
    # Keep the newest currently active approved avatar and any pending replacement.
    cursor.execute("""
        DELETE FROM player_avatars
        WHERE status = 'rejected'
           OR (
               status = 'approved'
               AND id NOT IN (
                   SELECT MAX(id)
                   FROM player_avatars
                   WHERE status = 'approved' AND is_active = 1
                   GROUP BY user_id
               )
           )
    """)
    db.commit()
    db.close()



def database_diagnostics():
    """Return safe database health details without exposing connection settings."""
    backend = "postgresql" if DATABASE_URL else "sqlite"
    db = None
    try:
        db = connect()
        db.execute("SELECT 1").fetchone()
        tables = {}
        for table in ("players", "story_progress", "battle_sessions", "daily_rewards"):
            row = db.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchone()
            tables[table] = int(row["count"])
        return {"backend": backend, "connected": True, "tables": tables}
    except Exception as exc:
        # Report only the exception class; never return connection details or credentials.
        return {"backend": backend, "connected": False, "error": type(exc).__name__}
    finally:
        if db is not None:
            db.close()

def add_feedback(user_id, username, player_name, category, message):
    """Store player feedback independently from gameplay and character progress."""
    db = connect()
    try:
        params = (int(user_id), username or None, player_name or None, category, message, int(time.time()))
        if DATABASE_URL:
            row = db.execute(
                """INSERT INTO player_feedback
                   (user_id, username, player_name, category, message, created_at)
                   VALUES(?,?,?,?,?,?) RETURNING id""",
                params,
            ).fetchone()
            feedback_id = row["id"]
        else:
            cursor = db.execute(
                """INSERT INTO player_feedback
                   (user_id, username, player_name, category, message, created_at)
                   VALUES(?,?,?,?,?,?)""",
                params,
            )
            feedback_id = cursor.lastrowid
        db.commit()
        return int(feedback_id)
    finally:
        db.close()


def get_feedback_moderation(user_id):
    """Return feedback-only moderation status; never affects game access or saves."""
    db = connect()
    try:
        row = db.execute(
            "SELECT violations, is_banned, ban_reason FROM feedback_moderation WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        if not row:
            return {"violations": 0, "is_banned": False, "ban_reason": None}
        return {
            "violations": int(row["violations"]),
            "is_banned": bool(row["is_banned"]),
            "ban_reason": row["ban_reason"],
        }
    finally:
        db.close()


def add_feedback_violation(user_id, reason):
    """Record a confirmed violation and apply a feedback-only ban after three strikes."""
    db = connect()
    try:
        now = int(time.time())
        row = db.execute(
            "SELECT violations FROM feedback_moderation WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        violations = (int(row["violations"]) if row else 0) + 1
        banned = 1 if violations >= 3 else 0
        db.execute(
            """INSERT INTO feedback_moderation
               (user_id, violations, is_banned, ban_reason, updated_at)
               VALUES(?,?,?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET
                 violations=excluded.violations,
                 is_banned=excluded.is_banned,
                 ban_reason=excluded.ban_reason,
                 updated_at=excluded.updated_at""",
            (int(user_id), violations, banned, str(reason)[:300], now),
        )
        db.commit()
        return {"violations": violations, "is_banned": bool(banned)}
    finally:
        db.close()


def add_feedback_appeal(user_id, message):
    """Store an appeal separately from feedback and gameplay progress."""
    db = connect()
    try:
        params = (int(user_id), str(message)[:2000], int(time.time()))
        if DATABASE_URL:
            row = db.execute(
                """INSERT INTO feedback_appeals (user_id, message, created_at)
                   VALUES(?,?,?) RETURNING id""", params
            ).fetchone()
            appeal_id = row["id"]
        else:
            cur = db.execute(
                "INSERT INTO feedback_appeals (user_id, message, created_at) VALUES(?,?,?)",
                params,
            )
            appeal_id = cur.lastrowid
        db.commit()
        return int(appeal_id)
    finally:
        db.close()


def get_player(user_id):
    db = connect()
    try:
        return db.execute("SELECT * FROM players WHERE id=?", (user_id,)).fetchone()
    finally:
        db.close()


def create_player(user_id, name, hero, hp, damage, armor):
    db = connect()
    try:
        cursor = db.cursor()
        cursor.execute(
            """INSERT OR IGNORE INTO players
            (id,name,hero,hp,current_hp,damage,armor,level,xp,floor,credits,inventory,equipment)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (user_id, name, hero, hp, hp, damage, armor, 1, 0, 1, 0, "iron_sword", "iron_sword")
        )
        db.commit()
        return cursor.rowcount == 1
    finally:
        db.close()


def update_current_hp(user_id, current_hp):
    """Persist current health without changing the character's maximum HP."""
    db = connect()
    try:
        with db:
            player = db.execute("SELECT hp FROM players WHERE id=?", (user_id,)).fetchone()
            if not player:
                return False
            maximum = max(1, int(player["hp"] or 1))
            value = max(0, min(int(current_hp), maximum))
            db.execute("UPDATE players SET current_hp=? WHERE id=?", (value, user_id))
            return True
    finally:
        db.close()


def use_health_potion(user_id, healing=30):
    """Atomically consume one health potion and restore health outside combat."""
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute(
            "SELECT hp,current_hp,inventory FROM players WHERE id=?",
            (user_id,)
        ).fetchone()
        if not player:
            db.rollback()
            return {"status": "no_player"}
        maximum = max(1, int(player["hp"] or 1))
        current = max(0, min(int(player["current_hp"] or 0), maximum))
        if current >= maximum:
            db.rollback()
            return {"status": "full_hp", "current_hp": current, "max_hp": maximum}
        items = [x for x in (player["inventory"] or "").split(",") if x]
        if "health_potion" not in items:
            db.rollback()
            return {"status": "no_potion"}
        items.remove("health_potion")
        restored = min(max(1, int(healing)), maximum - current)
        db.execute(
            "UPDATE players SET current_hp=?,inventory=? WHERE id=?",
            (current + restored, ",".join(items), user_id)
        )
        db.commit()
        return {
            "status": "used",
            "healed": restored,
            "current_hp": current + restored,
            "max_hp": maximum,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def heal_player(user_id, amount):
    """Restore a bounded amount of health and return the actual healing."""
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        return 0
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute("SELECT hp, current_hp FROM players WHERE id=?", (user_id,)).fetchone()
        if not player:
            db.rollback()
            return 0
        maximum = max(1, int(player["hp"] or 1))
        current = max(0, min(int(player["current_hp"] or 0), maximum))
        restored = min(amount, maximum - current)
        db.execute("UPDATE players SET current_hp=? WHERE id=?", (current + restored, user_id))
        db.commit()
        return restored
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def rest_player(user_id, cost=20, healing=40):
    """Treat wounds at the safe village, charging only for health actually restored."""
    if (isinstance(cost, bool) or not isinstance(cost, int) or cost < 0
            or isinstance(healing, bool) or not isinstance(healing, int) or healing <= 0):
        return {"ok": False, "error": "invalid_rest"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute(
            "SELECT hp, current_hp, credits FROM players WHERE id=?",
            (user_id,),
        ).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found"}
        maximum = max(1, int(player["hp"] or 1))
        current = max(0, min(int(player["current_hp"] or 0), maximum))
        restored = min(healing, maximum - current)
        if restored <= 0:
            db.rollback()
            return {"ok": False, "error": "hp_full"}
        if int(player["credits"] or 0) < cost:
            db.rollback()
            return {"ok": False, "error": "not_enough_credits"}
        db.execute(
            "UPDATE players SET current_hp=?, credits=credits-? WHERE id=?",
            (current + restored, cost, user_id),
        )
        db.commit()
        return {"ok": True, "healed": restored, "current_hp": current + restored,
                "max_hp": maximum, "credits_spent": cost}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_inventory(user_id):
    player = get_player(user_id)
    if not player or not player["inventory"]:
        return []
    return [item for item in player["inventory"].split(",") if item]


def create_promo_code(code, credits, xp, max_uses=100, expires_at=None, created_by=0,
                     reward_item=None, reward_quantity=1):
    """Create one creator-managed promo code with optional item reward."""
    code = str(code or "").strip().upper()
    credits, xp, max_uses, reward_quantity = int(credits), int(xp), int(max_uses), int(reward_quantity)
    if (not code or len(code) > 32 or not code.isascii()
            or not all(ch.isalnum() or ch in "_-" for ch in code)
            or credits < 0 or xp < 0
            or not 1 <= max_uses <= 100_000):
        return False
    if reward_item is not None:
        reward_item = str(reward_item).strip()
        item_data = ITEMS.get(reward_item)
        if not item_data or not 1 <= reward_quantity <= 99:
            return False
        if reward_quantity > 1 and item_data.get("type") not in {"material", "consumable"}:
            return False
    elif reward_quantity != 1:
        return False
    if credits + xp <= 0 and reward_item is None:
        return False
    db = connect()
    try:
        with db:
            cursor = db.execute(
                """INSERT INTO promo_codes
                   (code,credits,xp,max_uses,uses,expires_at,created_by,created_at,reward_item,reward_quantity)
                   VALUES(?,?,?,?,0,?,?,?,?,?)
                   ON CONFLICT(code) DO NOTHING""",
                (code, credits, xp, max_uses,
                 int(expires_at) if expires_at is not None else None,
                 int(created_by), int(time.time()), reward_item, reward_quantity),
            )
            return cursor.rowcount == 1
    finally:
        db.close()


def list_promo_codes(limit=30):
    db = connect()
    try:
        return db.execute(
            """SELECT code,credits,xp,max_uses,uses,expires_at,created_at,reward_item,reward_quantity
               FROM promo_codes ORDER BY created_at DESC,code LIMIT ?""",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
    finally:
        db.close()


def delete_promo_code(code):
    code = str(code or "").strip().upper()
    db = connect()
    try:
        with db:
            cursor = db.execute("DELETE FROM promo_codes WHERE code=?", (code,))
            return cursor.rowcount == 1
    finally:
        db.close()


def redeem_promo_code(user_id, code):
    """Redeem atomically: grants currencies, XP and optional items exactly once."""
    code = str(code or "").strip().upper()
    if not code or len(code) > 32:
        return {"status": "invalid"}

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        promo = db.execute(
            "SELECT credits,xp,max_uses,uses,expires_at,reward_item,reward_quantity "
            "FROM promo_codes WHERE code=?" + lock_clause,
            (code,),
        ).fetchone()
        if not promo:
            db.rollback()
            return {"status": "invalid"}

        now = int(time.time())
        if promo["expires_at"] is not None and int(promo["expires_at"]) <= now:
            db.rollback()
            return {"status": "expired"}
        if int(promo["uses"]) >= int(promo["max_uses"]):
            db.rollback()
            return {"status": "exhausted"}

        player = db.execute(
            "SELECT xp,level,hp,current_hp,damage,armor,credits,inventory,equipment "
            "FROM players WHERE id=?" + lock_clause,
            (int(user_id),),
        ).fetchone()
        if not player:
            db.rollback()
            return {"status": "no_player"}

        previous = db.execute(
            "SELECT 1 FROM promo_redemptions WHERE code=? AND user_id=?",
            (code, int(user_id)),
        ).fetchone()
        if previous:
            db.rollback()
            return {"status": "already_used"}

        reward_item = promo["reward_item"]
        reward_quantity = int(promo["reward_quantity"] or 1)
        inventory = [item for item in (player["inventory"] or "").split(",") if item]
        equipped = [item for item in (player["equipment"] or "").split(",") if item]
        if reward_item:
            item_data = ITEMS.get(reward_item)
            if not item_data:
                db.rollback()
                return {"status": "invalid_reward"}
            if item_data.get("type") not in {"material", "consumable"} and (
                reward_item in inventory or reward_item in equipped
            ):
                db.rollback()
                return {"status": "already_owned"}
            inventory.extend([reward_item] * reward_quantity)

        credits = int(promo["credits"])
        xp = int(promo["xp"])
        new_xp = int(player["xp"]) + xp
        new_level = max(1, 1 + new_xp // 500)
        levels_gained = max(0, new_level - int(player["level"]))
        new_hp = int(player["hp"]) + 20 * levels_gained
        new_current_hp = min(new_hp, int(player["current_hp"] or 0) + 20 * levels_gained)
        new_damage = int(player["damage"]) + 5 * levels_gained
        new_armor = int(player["armor"]) + 3 * levels_gained

        db.execute(
            "INSERT INTO promo_redemptions(code,user_id,redeemed_at) VALUES(?,?,?)",
            (code, int(user_id), now),
        )
        db.execute(
            """UPDATE players SET xp=?,level=?,credits=credits+?,hp=?,current_hp=?,damage=?,armor=?,inventory=?
               WHERE id=?""",
            (new_xp, new_level, credits, new_hp, new_current_hp, new_damage, new_armor,
             ",".join(inventory), int(user_id)),
        )
        db.execute("UPDATE promo_codes SET uses=uses+1 WHERE code=?", (code,))
        db.commit()
        result = {"status": "success", "code": code, "credits": credits, "xp": xp}
        if reward_item:
            result.update({
                "item": reward_item,
                "item_quantity": reward_quantity,
                "item_name": ITEMS[reward_item]["name"],
            })
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def add_reward(user_id, xp, credits, item=None):
    """Apply rewards and permanent level-up stat growth atomically."""
    db = connect()
    try:
        with db:
            player = db.execute("SELECT * FROM players WHERE id=?", (user_id,)).fetchone()
            if not player:
                return

            inventory = player["inventory"] or ""
            if item:
                items = [x for x in inventory.split(",") if x]
                if item not in items or item == "health_potion":
                    items.append(item)
                    inventory = ",".join(items)

            guild = db.execute(
                "SELECT guild_id FROM guild_members WHERE user_id=?", (user_id,)
            ).fetchone()
            territory_count = 0
            if guild:
                territory_count = int(db.execute(
                    "SELECT COUNT(*) AS n FROM guild_territories WHERE owner_guild_id=?",
                    (guild["guild_id"],),
                ).fetchone()["n"])
            territory_bonus_percent = min(10, territory_count * 2)
            xp = int(xp) + (int(xp) * territory_bonus_percent // 100)
            credits = int(credits) + (int(credits) * territory_bonus_percent // 100)

            new_xp = player["xp"] + xp
            new_level = max(1, 1 + new_xp // 500)
            levels_gained = max(0, new_level - player["level"])

            # Character progression: each level increases maximum HP, damage and armor.
            new_hp = player["hp"] + 20 * levels_gained
            new_current_hp = min(new_hp, int(player["current_hp"] or 0) + 20 * levels_gained)
            new_damage = player["damage"] + 5 * levels_gained
            new_armor = player["armor"] + 3 * levels_gained

            db.execute(
                """UPDATE players
                   SET xp=?, level=?, credits=?, inventory=?, hp=?, current_hp=?, damage=?, armor=?
                   WHERE id=?""",
                (new_xp, new_level, player["credits"] + credits, inventory,
                 new_hp, new_current_hp, new_damage, new_armor, user_id)
            )
    finally:
        db.close()



def grant_reward_once(user_id, reward_flag, xp=0, credits=0, item=None,
                      extra_flags=None, remove_flags=None, item_quantity=1,
                      extra_items=None, consume_item=None):
    """Atomically grant a one-time reward and persist its story/world marker."""
    if not reward_flag or xp < 0 or credits < 0:
        return False
    if item is not None and item not in ITEMS:
        return False
    if consume_item is not None and (consume_item not in ITEMS or ITEMS[consume_item].get("type") != "material"):
        return False
    if (isinstance(item_quantity, bool) or not isinstance(item_quantity, int)
            or item_quantity < 1 or item_quantity > 99):
        return False
    if item is None and item_quantity != 1:
        return False
    if item is not None and item_quantity > 1 and ITEMS[item].get("type") not in {"material", "consumable"}:
        return False
    extra_items = dict(extra_items or {})
    if len(extra_items) > 4:
        return False
    for extra_id, quantity in extra_items.items():
        if extra_id not in ITEMS or isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= 99:
            return False
        if quantity > 1 and ITEMS[extra_id].get("type") not in {"material", "consumable"}:
            return False

    extra_flags = list(extra_flags or [])
    remove_flags = set(remove_flags or [])
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO story_progress(user_id, scene, flags, completed) "
            "VALUES(?, 0, '[]', 0) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        progress = db.execute(            "SELECT flags FROM story_progress WHERE user_id=?" + lock_clause,
            (user_id,),
        ).fetchone()
        player = db.execute(
            "SELECT xp, level, hp, current_hp, damage, armor, credits, inventory "
            "FROM players WHERE id=?" + lock_clause,
            (user_id,),
        ).fetchone()
        if not progress or not player:
            db.rollback()
            return False

        try:
            flags = json.loads(progress["flags"] or "[]")
        except (TypeError, ValueError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        if reward_flag in flags:
            db.rollback()
            return False

        inventory = [value for value in (player["inventory"] or "").split(",") if value]
        if consume_item is not None:
            if consume_item not in inventory:
                db.rollback()
                return False
            inventory.remove(consume_item)
        drops = ([(item, item_quantity)] if item else []) + list(extra_items.items())
        for drop_id, quantity in drops:
            # Materials and consumables stack. Equipment stays unique; a duplicate
            # bonus equipment drop is simply converted by the caller to a fallback.
            if drop_id in inventory and ITEMS[drop_id].get("type") not in {"material", "consumable"}:
                if drop_id == item:
                    db.rollback()
                    return False
                continue
            inventory.extend([drop_id] * quantity)

        new_xp = player["xp"] + xp
        new_level = max(1, 1 + new_xp // 500)
        levels_gained = max(0, new_level - player["level"])
        flags = [value for value in flags if value not in remove_flags]
        flags.extend([reward_flag, *extra_flags])
        payload = json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":"))

        db.execute(
            "UPDATE players SET xp=?, level=?, credits=credits+?, hp=hp+?, current_hp=current_hp+?, "
            "damage=damage+?, armor=armor+?, inventory=? WHERE id=?",
            (new_xp, new_level, credits, 20 * levels_gained, 20 * levels_gained,
             5 * levels_gained, 3 * levels_gained, ",".join(inventory), user_id),
        )
        db.execute(
            "UPDATE story_progress SET flags=? WHERE user_id=?",
            (payload, user_id),
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def resolve_world_event_once(user_id, reward_flag, credits_loss=0, remove_flags=None, hp_damage=0):
    """Atomically consume one pending world event and apply a capped credit loss."""
    if (not reward_flag or isinstance(credits_loss, bool) or not isinstance(credits_loss, int)
            or credits_loss < 0 or isinstance(hp_damage, bool)
            or not isinstance(hp_damage, int) or hp_damage < 0):
        return None
    remove_flags = set(remove_flags or [])
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO story_progress(user_id, scene, flags, completed) "
            "VALUES(?, 0, '[]', 0) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        progress = db.execute(
            "SELECT flags FROM story_progress WHERE user_id=?" + lock_clause, (user_id,)
        ).fetchone()
        player = db.execute(
            "SELECT credits, hp, current_hp FROM players WHERE id=?" + lock_clause, (user_id,)
        ).fetchone()
        if not progress or not player:
            db.rollback()
            return None
        try:
            flags = json.loads(progress["flags"] or "[]")
        except (TypeError, ValueError):
            flags = []
        if not isinstance(flags, list) or reward_flag in flags:
            db.rollback()
            return None
        actual_loss = min(max(0, int(player["credits"] or 0)), credits_loss)
        flags = [value for value in flags if value not in remove_flags]
        flags.append(reward_flag)
        payload = json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":"))
        maximum_hp = max(1, int(player["hp"] or 1))
        current_hp = max(0, min(int(player["current_hp"] or 0), maximum_hp))
        new_hp = max(1, current_hp - hp_damage)
        db.execute("UPDATE players SET credits=credits-?, current_hp=? WHERE id=?",
                   (actual_loss, new_hp, user_id))
        db.execute("UPDATE story_progress SET flags=? WHERE user_id=?", (payload, user_id))
        db.commit()
        return actual_loss
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def spend_credits(user_id, amount):
    if amount < 0:
        return False
    db = connect()
    try:
        with db:
            row = db.execute("SELECT credits FROM players WHERE id=?", (user_id,)).fetchone()
            if not row or row["credits"] < amount:
                return False
            db.execute("UPDATE players SET credits=credits-? WHERE id=?", (amount, user_id))
            return True
    finally:
        db.close()



def buy_item(user_id, item, price, quantity=1):
    """Atomically charge credits and add the requested number of items."""
    if item not in ITEMS or price < 0 or not isinstance(quantity, int) or quantity < 1:
        return False
    if quantity > 1 and item != "health_potion":
        return False

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        player = db.execute(
            "SELECT credits, inventory FROM players WHERE id=?" + lock_clause,
            (user_id,),
        ).fetchone()
        if not player:
            db.rollback()
            return False

        items = [value for value in (player["inventory"] or "").split(",") if value]
        if item in items and item != "health_potion":
            db.rollback()
            return False
        if player["credits"] < price:
            db.rollback()
            return False

        items.extend([item] * quantity)
        db.execute(
            "UPDATE players SET credits=credits-?, inventory=? WHERE id=?",
            (price, ",".join(items), user_id),
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def exchange_winter_shards(user_id, item, price, quantity=1):
    """Atomically exchange seasonal shards for a winter merchant item."""
    if (item not in ITEMS or isinstance(price, bool) or not isinstance(price, int)
            or price < 1 or isinstance(quantity, bool) or not isinstance(quantity, int)
            or quantity < 1 or quantity > 10):
        return "invalid_winter_trade"
    if quantity > 1 and item != "health_potion":
        return "invalid_winter_trade"

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        player = db.execute(
            "SELECT inventory FROM players WHERE id=?" + lock_clause,
            (user_id,),
        ).fetchone()
        if not player:
            db.rollback()
            return "player_not_found"

        items = [value for value in (player["inventory"] or "").split(",") if value]
        if item in items and item != "health_potion":
            db.rollback()
            return "winter_item_already_owned"
        total_price = price * quantity
        shard_count = items.count("snowflake_shard")
        if shard_count < total_price:
            db.rollback()
            return "insufficient_snowflake_shards"

        remaining = total_price
        updated = []
        for value in items:
            if value == "snowflake_shard" and remaining:
                remaining -= 1
                continue
            updated.append(value)
        updated.extend([item] * quantity)
        db.execute(
            "UPDATE players SET inventory=? WHERE id=?",
            (",".join(updated), user_id),
        )
        db.commit()
        return {"ok": True, "remaining_shards": shard_count - total_price}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def sell_item(user_id, item, price):
    """Atomically remove one owned item and credit its sale proceeds."""
    if item not in ITEMS or price < 0:
        return False

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        player = db.execute(
            "SELECT inventory, equipment FROM players WHERE id=?" + lock_clause,
            (user_id,),
        ).fetchone()
        if not player:
            db.rollback()
            return False

        items = [value for value in (player["inventory"] or "").split(",") if value]
        if item not in items:
            db.rollback()
            return False
        items.remove(item)

        equipment = [value for value in (player["equipment"] or "").split(",") if value]
        if item in equipment:
            equipment.remove(item)

        db.execute(
            "UPDATE players SET inventory=?, equipment=?, credits=credits+? WHERE id=?",
            (",".join(items), ",".join(equipment), price, user_id),
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def add_item(user_id, item):
    if item not in ITEMS:
        return False
    db = connect()
    try:
        with db:
            player = db.execute("SELECT inventory FROM players WHERE id=?", (user_id,)).fetchone()
            if not player:
                return False
            items = [x for x in (player["inventory"] or "").split(",") if x]
            if item in items and item != "health_potion":
                return False
            items.append(item)
            db.execute("UPDATE players SET inventory=? WHERE id=?", (",".join(items), user_id))
            return True
    finally:
        db.close()


def remove_item(user_id, item):
    db = connect()
    try:
        with db:
            player = db.execute("SELECT inventory,equipment FROM players WHERE id=?", (user_id,)).fetchone()
            if not player:
                return False
            items = [x for x in (player["inventory"] or "").split(",") if x]
            if item not in items:
                return False
            items.remove(item)
            equipment_items = [x for x in (player["equipment"] or "").split(",") if x]
            if item in equipment_items:
                equipment_items.remove(item)
            db.execute(
                "UPDATE players SET inventory=?, equipment=? WHERE id=?",
                (",".join(items), ",".join(equipment_items), user_id)
            )
            return True
    finally:
        db.close()


def get_daily_claim(user_id):
    db = connect()
    try:
        row = db.execute("SELECT day_key FROM daily_rewards WHERE user_id=?", (user_id,)).fetchone()
        return row["day_key"] if row else None
    finally:
        db.close()


def set_daily_claim(user_id, day_key):
    db = connect()
    try:
        with db:
            db.execute(
                "INSERT INTO daily_rewards(user_id,day_key) VALUES(?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET day_key=excluded.day_key",
                (user_id, day_key)
            )
    finally:
        db.close()


def claim_daily_reward(user_id, day_key, xp=50, credits=250):
    """Atomically claim a daily reward; returns False if already claimed.

    The conditional upsert is the concurrency guard: PostgreSQL serializes
    conflicting updates on the user's primary key, and only the transaction
    that changes the day_key receives rowcount == 1.
    """
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute(
            "SELECT xp, level, hp, current_hp, damage, armor, credits FROM players WHERE id=?",
            (user_id,),
        ).fetchone()
        if not player:
            db.rollback()
            return False

        claim = db.execute(
            """
            INSERT INTO daily_rewards(user_id, day_key)
            VALUES(?, ?)
            ON CONFLICT(user_id) DO UPDATE
            SET day_key=excluded.day_key
            WHERE daily_rewards.day_key <> excluded.day_key
            """,
            (user_id, day_key),
        )
        if claim.rowcount != 1:
            db.rollback()
            return False

        new_xp = player["xp"] + xp
        new_level = max(1, 1 + new_xp // 500)
        levels_gained = max(0, new_level - player["level"])
        db.execute(
            """UPDATE players SET xp=?, level=?, credits=credits+?,
               hp=hp+?, current_hp=current_hp+?, damage=damage+?, armor=armor+? WHERE id=?""",
            (new_xp, new_level, credits, 20 * levels_gained, 20 * levels_gained,
             5 * levels_gained, 3 * levels_gained, user_id),
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def complete_tower(user_id):
    db = connect()
    try:
        with db:
            db.execute("UPDATE players SET tower_cleared=1 WHERE id=?", (user_id,))
    finally:
        db.close()


def complete_battle_victory(user_id, battle_id, defeated_floor, max_floor, xp_reward, credit_reward, item_drop=None, remaining_hp=None):
    """Atomically record a fight's reward and progression exactly once."""
    if not battle_id:
        return False

    db = connect()
    try:
        with db:
            player = db.execute(
                "SELECT xp, level, hp, damage, armor, credits, floor, tower_cleared, inventory "
                "FROM players WHERE id=?",
                (user_id,),
            ).fetchone()
            if not player:
                return False

            marker = db.execute(
                "INSERT OR IGNORE INTO battle_rewards(battle_id,user_id,floor,created_at) "
                "VALUES(?,?,?,?)",
                (battle_id, user_id, defeated_floor, int(time.time())),
            )
            if marker.rowcount != 1:
                return False

            new_xp = player["xp"] + xp_reward
            new_level = max(1, 1 + new_xp // 500)
            levels_gained = max(0, new_level - player["level"])
            new_floor = max(player["floor"], defeated_floor + 1) if defeated_floor < max_floor else player["floor"]
            tower_cleared = 1 if defeated_floor >= max_floor else player["tower_cleared"]

            inventory = [value for value in (player["inventory"] or "").split(",") if value]
            if item_drop in ITEMS and ITEMS[item_drop].get("type") == "material":
                inventory.append(item_drop)
            new_max_hp = int(player["hp"]) + 20 * levels_gained
            saved_hp = new_max_hp if remaining_hp is None else max(1, min(new_max_hp, int(remaining_hp) + 20 * levels_gained))
            db.execute(                """UPDATE players
                   SET xp=?, level=?, credits=credits+?, hp=?, current_hp=?, damage=damage+?,
                       armor=armor+?, floor=?, tower_cleared=?, inventory=?
                   WHERE id=?""",
                (new_xp, new_level, credit_reward, new_max_hp, saved_hp,
                 5 * levels_gained, 3 * levels_gained, new_floor, tower_cleared,
                 ",".join(inventory), user_id),
            )
            db.execute("DELETE FROM battle_sessions WHERE user_id=?", (user_id,))
            return True
    finally:
        db.close()


def top_players(limit=10):
    db = connect()
    try:
        return db.execute(
            "SELECT name, hero, level, xp, floor, credits FROM players "
            "ORDER BY floor DESC, level DESC, xp DESC, credits DESC LIMIT ?",
            (limit,)
        ).fetchall()
    finally:
        db.close()


def update_stats(user_id, hp=None, damage=None, armor=None):
    db = connect()
    try:
        with db:
            player = db.execute("SELECT * FROM players WHERE id=?", (user_id,)).fetchone()
            if not player:
                return
            new_max_hp = hp if hp is not None else player["hp"]
            new_current_hp = min(new_max_hp, int(player["current_hp"] or 0) + max(0, new_max_hp - player["hp"]))
            db.execute(
                "UPDATE players SET hp=?, current_hp=?, damage=?, armor=? WHERE id=?",
                (new_max_hp, new_current_hp,
                 damage if damage is not None else player["damage"],
                 armor if armor is not None else player["armor"], user_id)
            )
    finally:
        db.close()


def equip_item(user_id, item):
    # Consumables can be carried and used, but cannot be equipped.
    if ITEMS.get(item, {}).get("type") not in {"weapon", "armor", "helmet", "shield", "gloves", "boots", "ring", "amulet", "artifact"}:
        return False
    db = connect()
    try:
        with db:
            player = db.execute(
                "SELECT inventory, equipment FROM players WHERE id=?",
                (user_id,),
            ).fetchone()
            if not player:
                return False

            inventory = [x for x in (player["inventory"] or "").split(",") if x]
            if item not in inventory:
                return False

            equipment_items = [x for x in (player["equipment"] or "").split(",") if x]
            item_type = ITEMS[item]["type"]
            # Only one item of each equipment type can be active.
            equipment_items = [
                equipped for equipped in equipment_items
                if ITEMS.get(equipped, {}).get("type") != item_type
            ]
            equipment_items.append(item)
            db.execute(
                "UPDATE players SET equipment=? WHERE id=?",
                (",".join(equipment_items), user_id)
            )
            return True
    finally:
        db.close()


def unequip_item(user_id):
    db = connect()
    try:
        with db:
            db.execute("UPDATE players SET equipment='' WHERE id=?", (user_id,))
    finally:
        db.close()


def get_equipment(user_id):
    player = get_player(user_id)
    return player["equipment"] if player else ""


def next_floor(user_id):
    db = connect()
    try:
        with db:
            player = db.execute("SELECT floor FROM players WHERE id=?", (user_id,)).fetchone()
            if player:
                db.execute("UPDATE players SET floor=? WHERE id=?", (player["floor"] + 1, user_id))
    finally:
        db.close()



def _is_valid_battle_session(state):
    """Validate persisted combat data before gameplay code consumes it."""
    if not isinstance(state, dict):
        return False

    enemy = state.get("enemy")
    if not isinstance(enemy, dict):
        return False
    if not isinstance(enemy.get("name"), str) or not enemy["name"].strip():
        return False

    def valid_non_negative_integer(value):
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0

    if not valid_non_negative_integer(state.get("player_hp")):
        return False
    if not valid_non_negative_integer(state.get("enemy_hp")):
        return False
    if not valid_non_negative_integer(enemy.get("damage")) or enemy["damage"] <= 0:
        return False

    for key in ("skill_cooldown", "enemy_turns"):
        if key in state and not valid_non_negative_integer(state[key]):
            return False

    log = state.get("log", [])
    if not isinstance(log, list) or not all(isinstance(line, str) for line in log):
        return False

    battle_id = state.get("battle_id")
    if battle_id is not None and (not isinstance(battle_id, str) or not battle_id.strip()):
        return False

    return True


def get_battle_session(user_id, cleanup_invalid=True):
    db = connect()
    try:
        row = db.execute("SELECT state FROM battle_sessions WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            return None
        try:
            state = json.loads(row["state"])
        except (TypeError, ValueError):
            state = None

        if not _is_valid_battle_session(state):
            if cleanup_invalid:
                with db:
                    db.execute("DELETE FROM battle_sessions WHERE user_id=?", (user_id,))
            return None
        return state
    finally:
        db.close()


def save_battle_progress(user_id, state):
    """Atomically persist the battle turn and the player's current HP."""
    payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        player = db.execute(
            "SELECT hp FROM players WHERE id=?", (user_id,)
        ).fetchone()
        if not player:
            db.rollback()
            return False
        maximum = max(1, int(player["hp"] or 1))
        current_hp = max(0, min(int(state.get("player_hp", 0)), maximum))
        db.execute(
            "UPDATE players SET current_hp=? WHERE id=?",
            (current_hp, user_id),
        )
        db.execute(
            """INSERT INTO battle_sessions(user_id,state,updated_at)
               VALUES(?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET
               state=excluded.state,
               updated_at=excluded.updated_at""",
            (user_id, payload, int(time.time())),
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def save_battle_session(user_id, state):
    payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    db = connect()
    try:
        with db:
            db.execute(
                """INSERT INTO battle_sessions(user_id,state,updated_at)
                   VALUES(?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET
                   state=excluded.state,
                   updated_at=excluded.updated_at""",
                (user_id, payload, int(time.time()))
            )
    finally:
        db.close()

def delete_battle_session(user_id):
    db = connect()
    try:
        with db:
            db.execute("DELETE FROM battle_sessions WHERE user_id=?", (user_id,))
    finally:
        db.close()


def claim_battle_action_request(user_id, request_id, now=None, lease_seconds=300):
    """Claim a battle request ID once, or return its cached result on replay."""
    now = int(time.time() if now is None else now)
    db = connect()
    try:
        with db:
            cursor = db.execute(
                """INSERT INTO battle_action_requests
                       (user_id, request_id, status, response, created_at)
                   VALUES(?, ?, 'processing', NULL, ?)
                   ON CONFLICT(user_id, request_id) DO UPDATE SET
                       status='processing', response=NULL, created_at=excluded.created_at
                   WHERE battle_action_requests.status='processing'
                     AND battle_action_requests.created_at < ?""",
                (int(user_id), str(request_id), now, now - int(lease_seconds)),
            )
            if cursor.rowcount == 1:
                if now % 100 == 0:
                    db.execute(
                        "DELETE FROM battle_action_requests WHERE created_at < ?",
                        (now - 7 * 24 * 60 * 60,),
                    )
                return {"status": "claimed", "response": None}

            row = db.execute(
                "SELECT status, response FROM battle_action_requests WHERE user_id=? AND request_id=?",
                (int(user_id), str(request_id)),
            ).fetchone()
            if not row:
                return {"status": "unavailable", "response": None}
            if row["status"] == "complete" and row["response"]:
                try:
                    return {"status": "complete", "response": json.loads(row["response"])}
                except (TypeError, ValueError):
                    return {"status": "unavailable", "response": None}
            return {"status": "processing", "response": None}
    finally:
        db.close()


def complete_battle_action_request(user_id, request_id, response):
    payload = json.dumps(response, ensure_ascii=False, separators=(",", ":"))
    db = connect()
    try:
        with db:
            cursor = db.execute(
                """UPDATE battle_action_requests
                   SET status='complete', response=?
                   WHERE user_id=? AND request_id=? AND status='processing'""",
                (payload, int(user_id), str(request_id)),
            )
            return cursor.rowcount == 1
    finally:
        db.close()


def abandon_battle_action_request(user_id, request_id):
    db = connect()
    try:
        with db:
            db.execute(
                "DELETE FROM battle_action_requests WHERE user_id=? AND request_id=? AND status='processing'",
                (int(user_id), str(request_id)),
            )
    finally:
        db.close()



def move_world_position(user_id, expected_x, expected_y, direction):
    """Atomically move one tile from the expected position without touching other progress."""
    directions = {
        "north": (0, -1),
        "south": (0, 1),
        "west": (-1, 0),
        "east": (1, 0),
    }
    for value in (expected_x, expected_y):
        if isinstance(value, bool) or not isinstance(value, int) or abs(value) > 1_000_000_000:
            return None
    if direction not in directions:
        return None

    dx, dy = directions[direction]
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO story_progress(user_id, scene, flags, completed) "
            "VALUES(?, 0, '[]', 0) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        row = db.execute(
            "SELECT flags FROM story_progress WHERE user_id=?" + lock_clause,
            (user_id,),
        ).fetchone()
        if not row:
            db.rollback()
            return None

        try:
            flags = json.loads(row["flags"] or "[]")
        except (TypeError, ValueError):
            db.rollback()
            return None
        if not isinstance(flags, list) or not all(isinstance(flag, str) for flag in flags):
            db.rollback()
            return None

        current_x, current_y = 0, 0
        for flag in flags:
            if flag.startswith("world_pos_"):
                try:
                    current_x, current_y = map(int, flag[len("world_pos_"):].split("_", 1))
                    break
                except (TypeError, ValueError):
                    continue
        if (current_x, current_y) != (expected_x, expected_y):
            db.rollback()
            return None

        new_x, new_y = current_x + dx, current_y + dy
        if abs(new_x) > 1_000_000_000 or abs(new_y) > 1_000_000_000:
            db.rollback()
            return None

        # Check region access in the same transaction as the position update.
        # Existing saves already inside a region retain access to that region.
        from world import region_for_coordinates, region_is_unlocked
        current_region = region_for_coordinates(current_x, current_y)["id"]
        target_region = region_for_coordinates(new_x, new_y)["id"]
        if not region_is_unlocked(target_region, flags, current_region=current_region):
            db.rollback()
            return None

        flags = [flag for flag in flags if not flag.startswith("world_pos_")]
        flags.append(f"world_pos_{new_x}_{new_y}")
        # Preserve access for a legacy save that was already inside a region
        # before region discovery markers existed.
        if current_region != "ashen_reach":
            flags.append(f"world_region_discovered_{current_region}")
        if target_region != "ashen_reach":
            flags.append(f"world_region_discovered_{target_region}")
        payload = json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":"))
        db.execute("UPDATE story_progress SET flags=? WHERE user_id=?", (payload, user_id))
        db.commit()
        return {"x": new_x, "y": new_y}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_story_progress(user_id):
    """Return a player's saved story chapter state, or a fresh first-chapter state."""
    db = connect()
    try:
        row = db.execute(
            "SELECT scene, flags, completed FROM story_progress WHERE user_id=?",
            (user_id,),
        ).fetchone()
        if not row:
            return {"scene": 0, "flags": [], "completed": False}
        try:
            flags = json.loads(row["flags"] or "[]")
        except (TypeError, ValueError):
            flags = []
        return {
            "scene": max(0, min(int(row["scene"]), 3)),
            "flags": flags if isinstance(flags, list) else [],
            "completed": bool(row["completed"]),
        }
    finally:
        db.close()


def set_story_progress(user_id, scene, flags, completed=False):
    """Persist story choices without resetting existing character progress."""
    payload = json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":"))
    db = connect()
    try:
        with db:
            db.execute(
                """INSERT INTO story_progress(user_id, scene, flags, completed)
                   VALUES(?,?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET
                   scene=excluded.scene, flags=excluded.flags, completed=excluded.completed""",
                (user_id, max(0, min(int(scene), 3)), payload, int(bool(completed))),
            )
    finally:
        db.close()



def add_player_avatar(user_id, image_data, mime_type, max_slots=5):
    """Store an unapproved avatar if the player's pending/approved slot limit allows it."""
    db = connect()
    try:
        with db:
            # Pending uploads count toward the limit; rejected uploads are not retained.
            current = db.execute(
                "SELECT COUNT(*) AS count FROM player_avatars "
                "WHERE user_id=? AND status IN ('pending','approved')",
                (int(user_id),),
            ).fetchone()
            if int(current["count"] if current else 0) >= max(1, int(max_slots)):
                return {"ok": False, "error": "avatar_limit"}
            params = (int(user_id), image_data, str(mime_type), int(time.time()))
            if DATABASE_URL:
                row = db.execute(
                    """INSERT INTO player_avatars (user_id,image_data,mime_type,status,created_at)
                       VALUES(?,?,?,'pending',?) RETURNING id""", params
                ).fetchone()
                avatar_id = row["id"]
            else:
                cur = db.execute(
                    """INSERT INTO player_avatars (user_id,image_data,mime_type,status,created_at)
                       VALUES(?,?,?,'pending',?)""", params
                )
                avatar_id = cur.lastrowid
            return {"ok": True, "avatar_id": int(avatar_id)}
    finally:
        db.close()


def list_player_avatars(user_id):
    """Return only metadata; image bytes are served by an authenticated endpoint."""
    db = connect()
    try:
        # Purge legacy gallery entries: retain only the active avatar and pending replacement.
        db.execute(
            "DELETE FROM player_avatars WHERE user_id=? AND status='approved' AND is_active=0",
            (int(user_id),),
        )
        rows = db.execute(
            """SELECT id,status,rejection_reason,is_active,created_at
               FROM player_avatars WHERE user_id=? AND status IN ('pending','approved')
               ORDER BY created_at DESC,id DESC""",
            (int(user_id),),
        ).fetchall()
        return [{
            "id": int(row["id"]),
            "status": row["status"],
            "rejection_reason": row["rejection_reason"],
            "is_active": bool(row["is_active"]),
            "created_at": int(row["created_at"]),
        } for row in rows]
    finally:
        db.close()


def get_player_avatar_image(user_id, avatar_id):
    db = connect()
    try:
        return db.execute(
            """SELECT image_data,mime_type FROM player_avatars
               WHERE id=? AND user_id=? AND status='approved'""",
            (int(avatar_id), int(user_id)),
        ).fetchone()
    finally:
        db.close()


def select_player_avatar(user_id, avatar_id):
    db = connect()
    try:
        with db:
            row = db.execute(
                "SELECT id FROM player_avatars WHERE id=? AND user_id=? AND status='approved'",
                (int(avatar_id), int(user_id)),
            ).fetchone()
            if not row:
                return False
            db.execute("UPDATE player_avatars SET is_active=0 WHERE user_id=?", (int(user_id),))
            db.execute(
                "UPDATE player_avatars SET is_active=1 WHERE id=? AND user_id=?",
                (int(avatar_id), int(user_id)),
            )
            return True
    finally:
        db.close()


def review_player_avatar(avatar_id, status, reason=None):
    """Approve or reject one pending avatar; return owner for notification."""
    if status not in {"approved", "rejected"}:
        return None
    reason = str(reason or "").strip()[:300]
    if status == "rejected" and len(reason) < 3:
        return None
    db = connect()
    try:
        with db:
            row = db.execute(
                "SELECT id,user_id,status FROM player_avatars WHERE id=?",
                (int(avatar_id),),
            ).fetchone()
            if not row or row["status"] != "pending":
                return None
            db.execute(
                """UPDATE player_avatars SET status=?,rejection_reason=?,reviewed_at=?
                   WHERE id=? AND status='pending'""",
                (status, reason if status == "rejected" else None, int(time.time()), int(avatar_id)),
            )
            if status == "approved":
                # Approval atomically replaces the previous avatar; no gallery/history remains.
                db.execute(
                    "DELETE FROM player_avatars WHERE user_id=? AND id<>?",
                    (int(row["user_id"]), int(avatar_id)),
                )
                db.execute(
                    "UPDATE player_avatars SET is_active=1 WHERE id=? AND user_id=?",
                    (int(avatar_id), int(row["user_id"])),
                )
            else:
                # Keep the rejection reason for the notification only, not as player history.
                db.execute("DELETE FROM player_avatars WHERE id=?", (int(avatar_id),))
            return {"ok": True, "user_id": int(row["user_id"]), "status": status, "reason": reason}
    finally:
        db.close()


def delete_pending_player_avatar(avatar_id, user_id):
    """Remove a pending upload if delivery to the moderation queue failed."""
    db = connect()
    try:
        db.execute(
            "DELETE FROM player_avatars WHERE id=? AND user_id=? AND status='pending'",
            (int(avatar_id), int(user_id)),
        )
        db.commit()
    finally:
        db.close()


def remove_player_avatar(user_id):
    """Remove the current avatar and any pending replacement upload."""
    db = connect()
    try:
        with db:
            db.execute("DELETE FROM player_avatars WHERE user_id=?", (int(user_id),))
        return True
    finally:
        db.close()


def set_alpha_tester(user_id, chat_id, active=True):
    """Maintain the allowlist from verified Telegram membership in the alpha group."""
    db = connect()
    try:
        db.execute(
            """INSERT INTO alpha_testers(user_id,chat_id,joined_at,active)
               VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                 chat_id=excluded.chat_id, active=excluded.active""",
            (int(user_id), int(chat_id), int(time.time()), 1 if active else 0),
        )
        db.commit()
        return True
    finally:
        db.close()


def is_alpha_tester(user_id):
    db = connect()
    try:
        try:
            row = db.execute(
                "SELECT active FROM alpha_testers WHERE user_id=?",
                (int(user_id),),
            ).fetchone()
        except sqlite3.OperationalError as exc:
            # Isolated service tests may use a minimal database without migrations.
            if "no such table" in str(exc).lower():
                return False
            raise
        return bool(row and int(row["active"]) == 1)
    finally:
        db.close()


ALPHA_TEST_REWARDS = {
    "first_steps": {
        "label": "Первые шаги",
        "requirements": {"battles": 3, "searches": 2, "feedbacks": 1, "active_days": 2},
        "xp": 100, "credits": 250, "item": "health_potion",
    },
    "dedicated_tester": {
        "label": "Проверенный тестировщик",
        "requirements": {"battles": 10, "searches": 5, "feedbacks": 3, "active_days": 4},
        "xp": 250, "credits": 600, "item": "abyss_crystal",
    },
}


def record_alpha_test_activity(user_id, activity):
    """Record a verified gameplay/test action and atomically grant newly earned rewards."""
    columns = {"battle": "battles", "search": "searches", "feedback": "feedbacks"}
    column = columns.get(activity)
    if not column:
        return {"ok": False, "error": "invalid_activity", "earned": []}
    if not is_alpha_tester(user_id):
        return {"ok": False, "error": "not_alpha_tester", "earned": []}
    today = time.strftime("%Y-%m-%d", time.gmtime())
    db = connect()
    earned = []
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT OR IGNORE INTO alpha_test_progress(user_id) VALUES(?)",
            (int(user_id),),
        )
        lock_clause = " FOR UPDATE" if DATABASE_URL else ""
        progress = db.execute(
            "SELECT * FROM alpha_test_progress WHERE user_id=?" + lock_clause,
            (int(user_id),),
        ).fetchone()
        active_days = int(progress["active_days"])
        last_active_day = progress["last_active_day"]
        # Feedback is useful, but it must not count as a gameplay day.
        # Only a verified battle victory or successful world search does.
        if activity in {"battle", "search"} and last_active_day != today:
            active_days += 1
            last_active_day = today
        db.execute(
            "UPDATE alpha_test_progress SET " + column + "=" + column +
            "+1, active_days=?, last_active_day=? WHERE user_id=?",
            (active_days, last_active_day, int(user_id)),
        )
        progress = db.execute(
            "SELECT * FROM alpha_test_progress WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        player = db.execute("SELECT * FROM players WHERE id=?", (int(user_id),)).fetchone()
        if not player:
            db.rollback()
            return {"ok": False, "error": "player_not_found", "earned": []}

        for reward_id, reward in ALPHA_TEST_REWARDS.items():
            if not all(int(progress[key]) >= needed for key, needed in reward["requirements"].items()):
                continue
            claim = db.execute(
                "INSERT OR IGNORE INTO alpha_test_reward_claims(user_id,reward_id,created_at) VALUES(?,?,?)",
                (int(user_id), reward_id, int(time.time())),
            )
            if claim.rowcount != 1:
                continue

            new_xp_total = int(player["xp"]) + reward["xp"]
            new_level = max(1, 1 + new_xp_total // 500)
            levels_gained = max(0, new_level - int(player["level"]))
            inventory = [value for value in (player["inventory"] or "").split(",") if value]
            item = reward["item"]
            if item == "health_potion" or item not in inventory:
                inventory.append(item)
            db.execute(
                """UPDATE players SET xp=?, level=?, credits=credits+?, inventory=?,
                   hp=hp+?, current_hp=CASE WHEN current_hp+? > hp+? THEN hp+? ELSE current_hp+? END, damage=damage+?, armor=armor+?
                   WHERE id=?""",
                (new_xp_total, new_level, reward["credits"], ",".join(inventory),
                 20 * levels_gained, 20 * levels_gained, 20 * levels_gained,
                 20 * levels_gained, 20 * levels_gained,
                 5 * levels_gained, 3 * levels_gained, int(user_id)),
            )
            earned.append({
                "id": reward_id, "label": reward["label"], "xp": reward["xp"],
                "credits": reward["credits"], "item": item,
            })
            player = db.execute("SELECT * FROM players WHERE id=?", (int(user_id),)).fetchone()

        db.commit()
        return {"ok": True, "progress": dict(progress), "earned": earned}
    except Exception:
        db.rollback()
        return {"ok": False, "error": "database_error", "earned": []}
    finally:
        db.close()


def get_alpha_test_progress(user_id):
    """Return tester progress and one-time reward claims."""
    db = connect()
    try:
        progress = db.execute(
            "SELECT * FROM alpha_test_progress WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        claims = db.execute(
            "SELECT reward_id FROM alpha_test_reward_claims WHERE user_id=?",
            (int(user_id),),
        ).fetchall()
        return {
            "progress": dict(progress) if progress else {
                "battles": 0, "searches": 0, "feedbacks": 0, "active_days": 0,
            },
            "claimed": {row["reward_id"] for row in claims},
        }
    finally:
        db.close()
