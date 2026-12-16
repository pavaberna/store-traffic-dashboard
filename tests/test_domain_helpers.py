"""Az összevonás, a kiegészítés és az időátváltás egységtesztjei."""

from datetime import UTC, date, datetime, time

from backend.domain.aggregation import fill_missing_slots, merge_devices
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
