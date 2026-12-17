"""A témaspecifikus szabály: becsült bent tartózkodók száma és telítettségi riasztások."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from itertools import accumulate, groupby, pairwise
from typing import Literal

from backend.domain.aggregation import fill_missing_slots
from backend.domain.types import SLOT, SlotCount
from backend.domain.validation import validate_policy, validate_slots

Level = Literal["ok", "warning", "critical"]


@dataclass(frozen=True)
class OccupancyPolicy:
    """A bolt kapacitása és a figyelmeztetési arány."""

    capacity: int
    warn_ratio: float


@dataclass(frozen=True)
class SlotOccupancy:
    """Egy sáv eredménye: becsült létszám, szint, és hogy gyanús-e az adat."""

    slot_start: datetime
    occupancy: int
    level: Level
    inconsistent: bool


@dataclass(frozen=True)
class AlertWindow:
    """Egybefüggő riasztási időszak."""

    start: datetime
    end: datetime
    level: Literal["warning", "critical"]
    peak: int


@dataclass(frozen=True)
class OccupancyReport:
    """A szabály teljes eredménye egy üzleti napra."""

    slots: tuple[SlotOccupancy, ...]
    alerts: tuple[AlertWindow, ...]
    peak: int
    peak_at: datetime | None
    residual_at_close: int
    inconsistent_slots: int


@dataclass(frozen=True)
class DaySummary:
    """Egy nap telítettségének összefoglalója a hosszabb időszakos áttekintéshez."""

    day: date
    has_data: bool
    peak: int
    peak_at: datetime | None
    level: Level
    alert_count: int
    alert_minutes: int
    inconsistent_slots: int


EMPTY_REPORT = OccupancyReport(
    slots=(), alerts=(), peak=0, peak_at=None, residual_at_close=0, inconsistent_slots=0
)


def warn_threshold(policy: OccupancyPolicy) -> int:
    """A figyelmeztetési küszöb: a kapacitás és az arány szorzata felfelé kerekítve."""
    return math.ceil(policy.capacity * policy.warn_ratio)


def classify_level(occupancy: int, capacity: int, threshold: int) -> Level:
    """Egy létszám besorolása: critical, warning vagy ok."""
    if occupancy >= capacity:
        return "critical"
    if occupancy >= threshold:
        return "warning"
    return "ok"


def running_occupancy(slots: Sequence[SlotCount]) -> tuple[tuple[int, bool], ...]:
    """Sávonként a becsült létszám és az inkonzisztencia jelzője; üres boltból indul."""
    occupancies = accumulate(
        slots, lambda occ, slot: max(0, occ + slot.entries - slot.exits), initial=0
    )
    return tuple(
        (occ, previous + slot.entries - slot.exits < 0)
        for (previous, occ), slot in zip(pairwise(occupancies), slots, strict=True)
    )


def to_alert_window(members: Sequence[SlotOccupancy]) -> AlertWindow:
    """Egymást követő riasztó sávokból egy riasztási időszak."""
    return AlertWindow(
        start=members[0].slot_start,
        end=members[-1].slot_start + SLOT,
        level="critical" if any(m.level == "critical" for m in members) else "warning",
        peak=max(m.occupancy for m in members),
    )


def alert_windows(results: Sequence[SlotOccupancy]) -> tuple[AlertWindow, ...]:
    """Az egymást követő warning/critical sávok összevonása riasztási időszakokká."""
    runs = groupby(results, key=lambda r: r.level != "ok")
    return tuple(to_alert_window(tuple(group)) for is_alert, group in runs if is_alert)


def compute_occupancy(slots: Sequence[SlotCount], policy: OccupancyPolicy) -> OccupancyReport:
    """A szabály: sávonkénti létszám, szintek, riasztások, csúcs és záráskori maradék."""
    validate_policy(policy.capacity, policy.warn_ratio)
    validate_slots(slots)
    if not slots:
        return EMPTY_REPORT

    complete = fill_missing_slots(slots, slots[0].slot_start, slots[-1].slot_start + SLOT)
    threshold = warn_threshold(policy)
    results = tuple(
        SlotOccupancy(
            slot_start=slot.slot_start,
            occupancy=occ,
            level=classify_level(occ, policy.capacity, threshold),
            inconsistent=inconsistent,
        )
        for slot, (occ, inconsistent) in zip(complete, running_occupancy(complete), strict=True)
    )
    peak_slot = max(results, key=lambda r: r.occupancy)

    return OccupancyReport(
        slots=results,
        alerts=alert_windows(results),
        peak=peak_slot.occupancy,
        peak_at=peak_slot.slot_start,
        residual_at_close=results[-1].occupancy,
        inconsistent_slots=sum(r.inconsistent for r in results),
    )


def summarize_day(
    day: date, report: OccupancyReport, policy: OccupancyPolicy, has_data: bool
) -> DaySummary:
    """Egy nap eredménye tömören: csúcs, legrosszabb szint, riasztások száma és hossza."""
    return DaySummary(
        day=day,
        has_data=has_data,
        peak=report.peak,
        peak_at=report.peak_at,
        level=classify_level(report.peak, policy.capacity, warn_threshold(policy)),
        alert_count=len(report.alerts),
        alert_minutes=sum(int((a.end - a.start) / SLOT) * 15 for a in report.alerts),
        inconsistent_slots=report.inconsistent_slots,
    )
