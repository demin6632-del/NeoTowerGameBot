"""Creator-only player activity statistics for NEXUS."""
import time
import threading
from datetime import datetime, timezone
from database import connect

_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY = False

def _ensure_table(db):
    """Create statistics tables once per process, not on every player action."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY:
            return
        db.execute("""CREATE TABLE IF NOT EXISTS player_activity (
            user_id BIGINT PRIMARY KEY,
            first_seen_at BIGINT NOT NULL DEFAULT 0,
            last_seen_at BIGINT NOT NULL DEFAULT 0
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_player_activity_last_seen ON player_activity(last_seen_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS player_activity_sources (
            user_id BIGINT NOT NULL,
            source TEXT NOT NULL,
            last_seen_at BIGINT NOT NULL,
            PRIMARY KEY(user_id, source)
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_player_activity_sources_seen ON player_activity_sources(source, last_seen_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS player_onboarding_events (
            user_id BIGINT NOT NULL,
            event TEXT NOT NULL,
            occurred_at BIGINT NOT NULL,
            PRIMARY KEY(user_id, event)
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_player_onboarding_events_event ON player_onboarding_events(event, occurred_at)")
        # Commit schema DDL before writing activity rows so relation locks are
        # released early instead of being held during every request transaction.
        db.commit()
        _SCHEMA_READY = True
def record_player_activity(user_id, source="telegram"):
    now = int(time.time())
    db = connect()
    try:
        _ensure_table(db)
        db.execute("""INSERT INTO player_activity(user_id,first_seen_at,last_seen_at)
            VALUES(?,0,?) ON CONFLICT(user_id) DO UPDATE SET last_seen_at=excluded.last_seen_at""",
            (int(user_id), now))
        db.execute("""INSERT INTO player_activity_sources(user_id,source,last_seen_at)
            VALUES(?,?,?) ON CONFLICT(user_id,source) DO UPDATE SET last_seen_at=excluded.last_seen_at""",
            (int(user_id), str(source), now))
        db.commit()
    finally:
        db.close()

def mark_player_registered(user_id):
    now = int(time.time())
    db = connect()
    try:
        _ensure_table(db)
        db.execute("""INSERT INTO player_activity(user_id,first_seen_at,last_seen_at)
            VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET
            first_seen_at=CASE WHEN player_activity.first_seen_at=0 THEN excluded.first_seen_at ELSE player_activity.first_seen_at END,
            last_seen_at=CASE WHEN player_activity.last_seen_at>excluded.last_seen_at THEN player_activity.last_seen_at ELSE excluded.last_seen_at END""",
            (int(user_id), now, now))
        db.commit()
    finally:
        db.close()

def record_onboarding_event(user_id, event):
    """Record each onboarding milestone once per player; safe to call repeatedly."""
    now = int(time.time())
    db = connect()
    try:
        _ensure_table(db)
        db.execute(
            """INSERT INTO player_onboarding_events(user_id,event,occurred_at)
               VALUES(?,?,?) ON CONFLICT(user_id,event) DO NOTHING""",
            (int(user_id), str(event), now),
        )
        db.commit()
    finally:
        db.close()


def _backfill_existing_heroes(db, now):
    """Count legacy characters created before onboarding analytics existed.

    The players table is the source of truth for an existing hero. This only
    adds the missing analytics event; it never changes player/game data.
    """
    db.execute(
        """INSERT INTO player_onboarding_events(user_id,event,occurred_at)
           SELECT id, 'hero_created', ?
           FROM players
           WHERE hero IS NOT NULL AND TRIM(hero) <> ''
           ON CONFLICT(user_id,event) DO NOTHING""",
        (int(now),),
    )


def get_player_statistics(now=None):
    now = int(time.time() if now is None else now)
    day_start = int(datetime.fromtimestamp(now, timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp())
    db = connect()
    try:
        _ensure_table(db)
        _backfill_existing_heroes(db, now)
        db.commit()
        q = lambda sql, params=(): int(db.execute(sql, params).fetchone()["n"] or 0)
        return {
            "total_players": q("SELECT COUNT(*) AS n FROM players"),
            "active_24h": q("SELECT COUNT(*) AS n FROM player_activity WHERE last_seen_at>=?", (now-86400,)),
            "active_7d": q("SELECT COUNT(*) AS n FROM player_activity WHERE last_seen_at>=?", (now-7*86400,)),
            "telegram_active_24h": q("SELECT COUNT(DISTINCT user_id) AS n FROM player_activity_sources WHERE source='telegram' AND last_seen_at>=?", (now-86400,)),
            "telegram_active_7d": q("SELECT COUNT(DISTINCT user_id) AS n FROM player_activity_sources WHERE source='telegram' AND last_seen_at>=?", (now-7*86400,)),
            "miniapp_active_24h": q("SELECT COUNT(DISTINCT user_id) AS n FROM player_activity_sources WHERE source='miniapp' AND last_seen_at>=?", (now-86400,)),
            "miniapp_active_7d": q("SELECT COUNT(DISTINCT user_id) AS n FROM player_activity_sources WHERE source='miniapp' AND last_seen_at>=?", (now-7*86400,)),
            "alpha_testers": q("SELECT COUNT(*) AS n FROM alpha_testers WHERE active=1"),
            "new_today": q("SELECT COUNT(*) AS n FROM player_activity WHERE first_seen_at>=? AND first_seen_at>0", (day_start,)),
            "onboarding": {
                "hero_created": q("SELECT COUNT(*) AS n FROM player_onboarding_events WHERE event='hero_created'"),
                "first_adventure_started": q("SELECT COUNT(*) AS n FROM player_onboarding_events WHERE event='first_adventure_started'"),
                "miniapp_opened": q("SELECT COUNT(*) AS n FROM player_onboarding_events WHERE event='miniapp_opened'"),
                "first_discovery": q("SELECT COUNT(*) AS n FROM player_onboarding_events WHERE event='first_discovery'"),
                "first_quest_started": q("SELECT COUNT(*) AS n FROM player_onboarding_events WHERE event='first_quest_started'"),
                "first_quest_completed": q("SELECT COUNT(*) AS n FROM player_onboarding_events WHERE event='first_quest_completed'"),
            },
        }
    finally:
        db.close()
