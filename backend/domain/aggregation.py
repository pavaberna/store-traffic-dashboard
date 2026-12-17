"""Sávok összevonása, kiegészítése és időszakos összesítése."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import chain, groupby
from operator import attrgetter
from typing import Literal
from zoneinfo import ZoneInfo

from backend.domain.types import SLOT, SlotCount

Granularity = Literal["hour", "day", "week"]


@dataclass(frozen=True)
class TrafficBucket:
    """Egy óra, nap vagy hét összesített forgalma, a bolt helyi idejében."""

    start: datetime
    entries: int
    exits: int


def merge_devices(device_series: Iterable[Iterable[SlotCount]]) -> tuple[SlotCount, ...]:
    """Több eszköz sávjait időpontonként összeadja egyetlen, időrendben rendezett sorozattá."""
    ordered = sorted(chain.from_iterable(device_series), key=attrgetter("slot_start"))
    groups = (
        (start, tuple(group)) for start, group in groupby(ordered, key=attrgetter("slot_start"))
    )
    return tuple(
        SlotCount(
            slot_start=start,
            entries=sum(slot.entries for slot in group),
            exits=sum(slot.exits for slot in group),
        )
        for start, group in groups
    )


def fill_missing_slots(
    slots: Sequence[SlotCount], start: datetime, end: datetime
) -> tuple[SlotCount, ...]:
    """A [start, end) minden 15 perces sávja; a hiányzók 0/0 értéket kapnak."""
    by_start = {slot.slot_start: slot for slot in slots}
    count = int((end - start) / SLOT)
    moments = (start + i * SLOT for i in range(count))
    return tuple(by_start.get(moment, SlotCount(moment, 0, 0)) for moment in moments)


def bucket_start(moment: datetime, zone: ZoneInfo, granularity: Granularity) -> datetime:
    """Az időpont órájának, napjának vagy hetének (hétfő 0:00) kezdete a helyi időzónában."""
    local = moment.astimezone(zone).replace(minute=0, second=0, microsecond=0)
    if granularity == "hour":
        return local
    midnight = local.replace(hour=0)
    if granularity == "day":
        return midnight
    return midnight - timedelta(days=midnight.weekday())


def bucket_totals(
    slots: Iterable[SlotCount], tz_name: str, granularity: Granularity
) -> tuple[TrafficBucket, ...]:
    """A sávok összesítése óránként, naponta vagy hetente, a bolt helyi idejében."""
    zone = ZoneInfo(tz_name)
    ordered = sorted(slots, key=attrgetter("slot_start"))
    groups = groupby(ordered, key=lambda s: bucket_start(s.slot_start, zone, granularity))
    return tuple(
        TrafficBucket(
            start=start,
            entries=sum(s.entries for s in members),
            exits=sum(s.exits for s in members),
        )
        for start, members in ((start, tuple(group)) for start, group in groups)
    )
