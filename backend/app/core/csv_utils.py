"""Shared CSV export utilities for HireSense.

Provides consistent local-timezone (IST) timestamp formatting and formula-injection
protection so exported spreadsheets render safely in Excel and LibreOffice.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.datetime_utils import ensure_utc

IST_TIMEZONE = ZoneInfo("Asia/Kolkata")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: object) -> str:
    """Prevent spreadsheet formula injection while keeping readable cell values intact."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in FORMULA_PREFIXES:
        return f"'{text}"
    return text


def format_csv_timestamp(dt: datetime | None) -> str:
    """Format a stored UTC datetime consistently as an explicit IST timestamp for CSV export."""
    utc_dt = ensure_utc(dt)
    if utc_dt is None:
        return ""
    ist_dt = utc_dt.astimezone(IST_TIMEZONE)
    return ist_dt.strftime("%Y-%m-%d %H:%M:%S IST")
