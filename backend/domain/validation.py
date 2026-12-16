"""A sávadatok és a telítettségi beállítások ellenőrzése."""

from collections.abc import Sequence
from datetime import datetime
from itertools import pairwise

from backend.domain.types import AGE_BANDS, GENDERS, DeviceReading, SlotCount


def is_aware(moment: datetime) -> bool:
    """Igaz, ha az időpont időzónával ellátott."""
    return moment.tzinfo is not None and moment.utcoffset() is not None


def is_on_grid(moment: datetime) -> bool:
    """Igaz, ha az időpont 15 perces rácsra esik."""
    return moment.minute % 15 == 0 and moment.second == 0 and moment.microsecond == 0


def validate_slot(slot: SlotCount) -> None:
    """Egy sáv ellenőrzése; hiba esetén ValueError."""
    if not is_aware(slot.slot_start):
        raise ValueError(f"Időzóna nélküli időpont: {slot.slot_start.isoformat()}")
    if not is_on_grid(slot.slot_start):
        raise ValueError(f"Nem 15 perces rácsra eső időpont: {slot.slot_start.isoformat()}")
    if slot.entries < 0 or slot.exits < 0:
        raise ValueError(
            f"Negatív érték a(z) {slot.slot_start.isoformat()} sávban: "
            f"belépés={slot.entries}, kilépés={slot.exits}"
        )


def validate_slots(slots: Sequence[SlotCount]) -> None:
    """Sávsorozat ellenőrzése: minden sáv érvényes, az időpontok szigorúan növekvők."""
    for slot in slots:
        validate_slot(slot)
    for previous, current in pairwise(slots):
        if current.slot_start <= previous.slot_start:
            raise ValueError(
                f"Az időpontok nem szigorúan növekvők vagy ismétlődnek: "
                f"{previous.slot_start.isoformat()} után {current.slot_start.isoformat()}"
            )


def validate_readings(readings: Sequence[DeviceReading]) -> None:
    """Kameraadatok ellenőrzése: a sávok érvényesek, a demográfia összege egyezik a belépőkkel."""
    validate_slots([SlotCount(r.slot_start, r.entries, r.exits) for r in readings])
    for reading in readings:
        moment = reading.slot_start.isoformat()
        for group in reading.demographics:
            if group.gender not in GENDERS or group.age_band not in AGE_BANDS:
                raise ValueError(
                    f"Ismeretlen demográfiai csoport a(z) {moment} sávban: "
                    f"{group.gender}/{group.age_band}"
                )
            if group.count < 0:
                raise ValueError(f"Negatív demográfiai érték a(z) {moment} sávban")
        total = sum(group.count for group in reading.demographics)
        if total != reading.entries:
            raise ValueError(
                f"A demográfiai bontás összege ({total}) eltér a belépők számától "
                f"({reading.entries}) a(z) {moment} sávban"
            )


def validate_policy(capacity: int, warn_ratio: float) -> None:
    """A kapacitás és a figyelmeztetési arány ellenőrzése."""
    if capacity <= 0:
        raise ValueError(f"A kapacitásnak pozitívnak kell lennie (kapott: {capacity})")
    if not 0 < warn_ratio <= 1:
        raise ValueError(
            f"A figyelmeztetési aránynak a (0, 1] tartományba kell esnie (kapott: {warn_ratio})"
        )
