"""Sávok összevonása és kiegészítése."""

from collections.abc import Iterable, Sequence
from datetime import datetime
from itertools import chain, groupby
from operator import attrgetter

from backend.domain.types import SLOT, SlotCount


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
