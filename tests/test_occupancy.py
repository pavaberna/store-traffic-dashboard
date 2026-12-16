"""A telítettségi szabály egységtesztjei."""

from datetime import UTC, datetime

import pytest

from backend.domain.occupancy import OccupancyPolicy, compute_occupancy
from backend.domain.types import SlotCount
from tests.fixtures.traffic_cases import CASES, POLICY, Case, at, slots_from


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_compute_occupancy_expected_results(case: Case) -> None:
    """Az A–F esetek: létszám, szintek, riasztások, csúcs, maradék és inkonzisztens sávok."""
    report = compute_occupancy(slots_from(case.counts), POLICY)

    assert [s.occupancy for s in report.slots] == case.occupancies
    assert [s.level for s in report.slots] == case.levels
    assert [(a.start, a.end, a.level, a.peak) for a in report.alerts] == [
        (at(start), at(end), level, peak) for start, end, level, peak in case.alerts
    ]
    assert report.peak == case.peak
    assert report.peak_at == (at(case.peak_at) if case.peak_at else None)
    assert report.residual_at_close == case.residual
    assert report.inconsistent_slots == case.inconsistent


def test_inconsistent_slot_is_flagged() -> None:
    """A D esetben pontosan a második sáv inkonzisztens."""
    report = compute_occupancy(slots_from([(2, 0), (0, 5), (3, 0)]), POLICY)

    assert [s.inconsistent for s in report.slots] == [False, True, False]


def test_missing_slot_counts_as_zero() -> None:
    """A kihagyott 10:15-ös sáv 0/0-ként kerül be, a létszám változatlan marad."""
    slots = [SlotCount(at("10:00"), 3, 0), SlotCount(at("10:30"), 0, 1)]

    report = compute_occupancy(slots, POLICY)

    assert [(s.slot_start, s.occupancy) for s in report.slots] == [
        (at("10:00"), 3),
        (at("10:15"), 3),
        (at("10:30"), 2),
    ]


@pytest.mark.parametrize(
    ("slots", "policy"),
    [
        pytest.param([], OccupancyPolicy(capacity=0, warn_ratio=0.8), id="nulla_kapacitas"),
        pytest.param([], OccupancyPolicy(capacity=10, warn_ratio=1.5), id="hibas_arany"),
        pytest.param([SlotCount(at("10:00"), -1, 0)], POLICY, id="negativ_belepes"),
        pytest.param(
            [SlotCount(at("10:00"), 1, 0), SlotCount(at("10:00"), 1, 0)],
            POLICY,
            id="duplikalt_idopont",
        ),
        pytest.param([SlotCount(at("10:07"), 1, 0)], POLICY, id="racson_kivul"),
        pytest.param([SlotCount(datetime(2026, 11, 2, 10, 0), 1, 0)], POLICY, id="idozona_nelkul"),
    ],
)
def test_compute_occupancy_rejects_invalid_input(
    slots: list[SlotCount], policy: OccupancyPolicy
) -> None:
    """G eset: hibás bemenetre ValueError."""
    with pytest.raises(ValueError):
        compute_occupancy(slots, policy)


def test_input_is_not_modified() -> None:
    """Tiszta függvény: a bemeneti lista a hívás után változatlan."""
    slots = slots_from([(5, 0), (4, 1)])
    snapshot = list(slots)

    compute_occupancy(slots, POLICY)

    assert slots == snapshot


def test_same_input_gives_same_result() -> None:
    """Tiszta függvény: azonos bemenetre azonos eredmény."""
    slots = slots_from([(9, 0), (0, 5), (6, 0)])

    assert compute_occupancy(slots, POLICY) == compute_occupancy(slots, POLICY)


def test_works_with_utc_dates() -> None:
    """Az eredmény időpontjai UTC-ben maradnak."""
    report = compute_occupancy(slots_from([(1, 0)]), POLICY)

    assert report.slots[0].slot_start.tzinfo == UTC
