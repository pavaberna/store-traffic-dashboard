"""Az összevonás, a kiegészítés és az időátváltás egységtesztjei."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from backend.domain.aggregation import (
    bucket_start,
    bucket_totals,
    fill_missing_slots,
    merge_devices,
)
from backend.domain.timeutil import local_day_bounds_utc, opening_hours_utc
from backend.domain.types import SlotCount
from tests.fixtures.traffic_cases import at


def test_merge_devices_sums_per_slot() -> None:
    """Két eszköz azonos sávjai összeadódnak, az eredmény időrendben van."""
    main_door = [SlotCount(at("10:00"), 7, 1), SlotCount(at("10:15"), 3, 2)]
    side_door = [SlotCount(at("10:15"), 1, 1), SlotCount(at("10:00"), 3, 0)]

    merged = merge_devices([main_door, side_door])

    assert merged == (SlotCount(at("10:00"), 10, 1), SlotCount(at("10:15"), 4, 3))


def test_fill_missing_slots_adds_zero_slots() -> None:
    """A hiányzó sávok 0/0 értékkel kerülnek be a megadott intervallumban."""
    filled = fill_missing_slots([SlotCount(at("10:15"), 2, 0)], at("10:00"), at("10:45"))

    assert filled == (
        SlotCount(at("10:00"), 0, 0),
        SlotCount(at("10:15"), 2, 0),
        SlotCount(at("10:30"), 0, 0),
    )


def test_local_day_bounds_in_budapest_winter() -> None:
    """Téli időszámításban a budapesti nap 23:00 UTC-kor kezdődik."""
    start, end = local_day_bounds_utc(date(2026, 11, 2), "Europe/Budapest")

    assert start == datetime(2026, 11, 1, 23, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 2, 23, 0, tzinfo=UTC)


def test_opening_hours_in_budapest_summer() -> None:
    """Nyári időszámításban a 07:00-s nyitás 05:00 UTC."""
    opening, closing = opening_hours_utc(date(2026, 7, 1), "Europe/Budapest", time(7), time(21))

    assert opening == datetime(2026, 7, 1, 5, 0, tzinfo=UTC)
    assert closing == datetime(2026, 7, 1, 19, 0, tzinfo=UTC)


def test_week_bucket_starts_on_local_monday_across_dst() -> None:
    """A 2026-10-25-i óraátállítás hetében is a helyi hétfő 0:00 a hét kezdete."""
    zone = ZoneInfo("Europe/Budapest")
    sunday_evening = datetime(2026, 10, 25, 18, 30, tzinfo=UTC)

    start = bucket_start(sunday_evening, zone, "week")

    assert start == datetime(2026, 10, 19, 0, 0, tzinfo=zone)
    assert start.utcoffset().total_seconds() == 2 * 3600


def test_bucket_totals_per_week() -> None:
    """Vasárnap és a következő hétfő más hétbe kerül, a hét napjai összeadódnak."""
    slots = [
        SlotCount(datetime(2026, 11, 2, 9, 0, tzinfo=UTC), 5, 1),
        SlotCount(datetime(2026, 11, 4, 9, 0, tzinfo=UTC), 3, 2),
        SlotCount(datetime(2026, 11, 8, 9, 0, tzinfo=UTC), 2, 2),
        SlotCount(datetime(2026, 11, 9, 9, 0, tzinfo=UTC), 7, 0),
    ]

    weeks = bucket_totals(slots, "Europe/Budapest", "week")

    assert [(w.start.date(), w.entries, w.exits) for w in weeks] == [
        (date(2026, 11, 2), 10, 5),
        (date(2026, 11, 9), 7, 0),
    ]
