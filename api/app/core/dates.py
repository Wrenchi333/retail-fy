"""India time and Indian financial-year (April–March) helpers."""

from datetime import UTC, date, datetime, timedelta, timezone

# IST has no daylight saving, so a fixed offset is exact (and needs no tz database on Windows).
IST = timezone(timedelta(hours=5, minutes=30), "IST")
GST_START = date(2017, 7, 1)

# Festival shopping weeks (inclusive), when kirana sales rise. Used by the sales forecast and the demo data.
# shortcut: covers 2026 only; add each new year's dates (they move with the Hindu calendar) before the season.
FESTIVALS: list[tuple[date, date, str]] = [
    (date(2026, 9, 14), date(2026, 9, 24), "Ganesh Chaturthi"),
    (date(2026, 10, 11), date(2026, 10, 20), "Navratri and Dussehra"),
    (date(2026, 11, 2), date(2026, 11, 11), "Diwali"),
]


def festival_on(d: date) -> str | None:
    return next((name for start, end, name in FESTIVALS if start <= d <= end), None)


def today_ist() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def fy_start(d: date) -> date:
    """1 April of the financial year containing d."""
    return date(d.year if d.month >= 4 else d.year - 1, 4, 1)


def fy_label(start: date) -> str:
    """FY 2026-27 for the year starting 1 Apr 2026."""
    return f"FY {start.year}-{str(start.year + 1)[-2:]}"


def month_start(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, months: int) -> date:
    """First day of the month `months` away from d's month."""
    m = d.month - 1 + months
    return date(d.year + m // 12, m % 12 + 1, 1)


def week_start(d: date) -> date:
    """Monday of d's week."""
    return d - timedelta(days=d.weekday())
