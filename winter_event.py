"""Date window for the NEXUS Winter of Abyss seasonal event."""
from datetime import date, datetime, timezone


WINTER_EVENT_START = date(2026, 12, 30)
WINTER_EVENT_END = date(2027, 1, 14)


def winter_event_active(today: date | None = None) -> bool:
    """Return whether the seasonal event is active on the supplied UTC date."""
    current_date = today or datetime.now(timezone.utc).date()
    return WINTER_EVENT_START <= current_date <= WINTER_EVENT_END
