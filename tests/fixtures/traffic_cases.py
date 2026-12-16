"""A telítettségi szabály kézzel levezetett tesztesetei.

Kapacitás 10, figyelmeztetési arány 0.8, így a figyelmeztetési küszöb ceil(8.0) = 8.
Minden sáv 10:00-tól indul, 15 percenként. Az elvárt értékek kézzel számoltak.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from backend.domain.occupancy import OccupancyPolicy
from backend.domain.types import SlotCount

POLICY = OccupancyPolicy(capacity=10, warn_ratio=0.8)


def at(hhmm: str) -> datetime:
    """'10:15' alakú időpontból UTC datetime a rögzített tesztnapon."""
    hour, minute = map(int, hhmm.split(":"))
    return datetime(2026, 11, 2, hour, minute, tzinfo=UTC)


def slots_from(counts: list[tuple[int, int]]) -> list[SlotCount]:
    """(belépés, kilépés) párokból 10:00-tól induló, egymást követő sávok."""
    times = ["10:00", "10:15", "10:30", "10:45", "11:00"]
    return [SlotCount(at(t), e, x) for t, (e, x) in zip(times, counts, strict=False)]


@dataclass(frozen=True)
class Case:
    """Egy teszteset bemenete és elvárt eredménye."""

    name: str
    counts: list[tuple[int, int]]
    occupancies: list[int]
    levels: list[str]
    alerts: list[tuple[str, str, str, int]]
    peak: int
    peak_at: str | None
    residual: int
    inconsistent: int


CASES = [
    Case(
        name="A_normal",
        counts=[(5, 0), (4, 1), (3, 1), (0, 6)],
        occupancies=[5, 8, 10, 4],
        levels=["ok", "warning", "critical", "ok"],
        alerts=[("10:15", "10:45", "critical", 10)],
        peak=10,
        peak_at="10:30",
        residual=4,
        inconsistent=0,
    ),
    Case(
        name="B_hatar_alatt",
        counts=[(7, 0), (0, 7)],
        occupancies=[7, 0],
        levels=["ok", "ok"],
        alerts=[],
        peak=7,
        peak_at="10:00",
        residual=0,
        inconsistent=0,
    ),
    Case(
        name="C_pont_a_kuszobon",
        counts=[(8, 0), (0, 8)],
        occupancies=[8, 0],
        levels=["warning", "ok"],
        alerts=[("10:00", "10:15", "warning", 8)],
        peak=8,
        peak_at="10:00",
        residual=0,
        inconsistent=0,
    ),
    Case(
        name="D_szenzorhiba",
        counts=[(2, 0), (0, 5), (3, 0)],
        occupancies=[2, 0, 3],
        levels=["ok", "ok", "ok"],
        alerts=[],
        peak=3,
        peak_at="10:30",
        residual=3,
        inconsistent=1,
    ),
    Case(
        name="E_ket_kulon_riasztas",
        counts=[(9, 0), (0, 5), (6, 0)],
        occupancies=[9, 4, 10],
        levels=["warning", "ok", "critical"],
        alerts=[("10:00", "10:15", "warning", 9), ("10:30", "10:45", "critical", 10)],
        peak=10,
        peak_at="10:30",
        residual=10,
        inconsistent=0,
    ),
    Case(
        name="F_ures",
        counts=[],
        occupancies=[],
        levels=[],
        alerts=[],
        peak=0,
        peak_at=None,
        residual=0,
        inconsistent=0,
    ),
]
