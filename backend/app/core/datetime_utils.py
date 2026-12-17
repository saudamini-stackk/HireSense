from datetime import datetime, timezone


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Attach UTC timezone to naive datetimes or convert aware datetimes to UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_utc_iso(dt: datetime | None) -> str | None:
    """Serialize datetimes consistently as timezone-aware UTC ISO-8601 strings."""
    utc_dt = ensure_utc(dt)
    return utc_dt.isoformat() if utc_dt is not None else None


def to_sqlite_utc(dt: datetime | None) -> datetime | None:
    """Convert any aware or naive datetime to naive UTC for accurate SQLite comparison."""
    utc_dt = ensure_utc(dt)
    return utc_dt.replace(tzinfo=None) if utc_dt is not None else None
