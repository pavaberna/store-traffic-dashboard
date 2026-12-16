"""Átváltás a bolt helyi üzleti napja és az UTC időintervallum között."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def local_day_bounds_utc(day: date, tz_name: str) -> tuple[datetime, datetime]:
    """A helyi nap kezdete és vége (következő nap éjfél) UTC-ben."""
    zone = ZoneInfo(tz_name)
    start_local = datetime.combine(day, time.min, tzinfo=zone)
    end_local = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def opening_hours_utc(
    day: date, tz_name: str, opening: time, closing: time
) -> tuple[datetime, datetime]:
    """A nyitás és a zárás időpontja az adott helyi napon, UTC-ben."""
    zone = ZoneInfo(tz_name)
    open_local = datetime.combine(day, opening, tzinfo=zone)
    close_local = datetime.combine(day, closing, tzinfo=zone)
    return open_local.astimezone(UTC), close_local.astimezone(UTC)
