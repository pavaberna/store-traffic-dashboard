"""Forgalmi sávok mentése (idempotens upsert) és lekérdezése."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.db.models import Device, ImportRun, TrafficDemographic, TrafficRecord
from backend.domain.types import DeviceReading, SlotCount

logger = logging.getLogger("footfall.repository.traffic")


@dataclass
class UpsertCounts:
    """Az upsert eredménye: új, frissített és változatlanul hagyott sávok száma."""

    inserted: int = 0
    updated: int = 0
    skipped: int = 0


def _same_values(record: TrafficRecord, reading: DeviceReading) -> bool:
    stored = {(d.gender, d.age_band, d.count) for d in record.demographics}
    incoming = {(d.gender, d.age_band, d.count) for d in reading.demographics}
    return (
        record.entries == reading.entries and record.exits == reading.exits and stored == incoming
    )


def _demographic_rows(reading: DeviceReading) -> list[TrafficDemographic]:
    return [
        TrafficDemographic(gender=d.gender, age_band=d.age_band, count=d.count)
        for d in reading.demographics
    ]


def upsert_readings(
    session: Session,
    device_id: int,
    readings: Sequence[DeviceReading],
    import_run_id: int | None,
    now: datetime,
) -> UpsertCounts:
    """Sávok mentése: új → beszúrás, azonos → kihagyás, eltérő → frissítés, kézi → kihagyás."""
    counts = UpsertCounts()
    if not readings:
        return counts

    existing = {
        record.slot_start: record
        for record in session.scalars(
            select(TrafficRecord)
            .options(selectinload(TrafficRecord.demographics))
            .where(
                TrafficRecord.device_id == device_id,
                TrafficRecord.slot_start >= readings[0].slot_start,
                TrafficRecord.slot_start <= readings[-1].slot_start,
            )
        )
    }

    for reading in readings:
        record = existing.get(reading.slot_start)
        if record is None:
            session.add(
                TrafficRecord(
                    device_id=device_id,
                    slot_start=reading.slot_start,
                    entries=reading.entries,
                    exits=reading.exits,
                    source="device",
                    import_run_id=import_run_id,
                    updated_at=now,
                    demographics=_demographic_rows(reading),
                )
            )
            counts.inserted += 1
        elif record.source == "manual":
            logger.warning(
                "Kézzel rögzített sáv, nem írom felül: eszköz=%d, időpont=%s",
                device_id,
                reading.slot_start.isoformat(),
            )
            counts.skipped += 1
        elif _same_values(record, reading):
            counts.skipped += 1
        else:
            record.entries = reading.entries
            record.exits = reading.exits
            record.import_run_id = import_run_id
            record.updated_at = now
            record.demographics = _demographic_rows(reading)
            counts.updated += 1

    session.flush()
    return counts


def store_slots(
    session: Session, store_id: int, start: datetime, end: datetime
) -> dict[int, list[SlotCount]]:
    """Egy bolt sávjai eszközönként a [start, end) időszakra."""
    rows = session.execute(
        select(
            TrafficRecord.device_id,
            TrafficRecord.slot_start,
            TrafficRecord.entries,
            TrafficRecord.exits,
        )
        .join(Device, Device.id == TrafficRecord.device_id)
        .where(
            Device.store_id == store_id,
            TrafficRecord.slot_start >= start,
            TrafficRecord.slot_start < end,
        )
        .order_by(TrafficRecord.slot_start)
    )
    by_device: dict[int, list[SlotCount]] = {}
    for device_id, slot_start, entries, exits in rows:
        by_device.setdefault(device_id, []).append(SlotCount(slot_start, entries, exits))
    return by_device


def store_data_range(session: Session, store_id: int) -> tuple[datetime | None, datetime | None]:
    """Egy bolt legkorábbi és legkésőbbi sávjának kezdete (adat nélkül None, None)."""
    first, last = session.execute(
        select(func.min(TrafficRecord.slot_start), func.max(TrafficRecord.slot_start))
        .join(Device, Device.id == TrafficRecord.device_id)
        .where(Device.store_id == store_id)
    ).one()
    return first, last


def store_demographics(
    session: Session, store_id: int, start: datetime, end: datetime
) -> list[tuple[str, str, int]]:
    """Egy bolt belépői nem és korcsoport szerint összesítve a [start, end) időszakra."""
    rows = session.execute(
        select(
            TrafficDemographic.gender,
            TrafficDemographic.age_band,
            func.sum(TrafficDemographic.count),
        )
        .join(TrafficRecord, TrafficRecord.id == TrafficDemographic.traffic_record_id)
        .join(Device, Device.id == TrafficRecord.device_id)
        .where(
            Device.store_id == store_id,
            TrafficRecord.slot_start >= start,
            TrafficRecord.slot_start < end,
        )
        .group_by(TrafficDemographic.gender, TrafficDemographic.age_band)
    )
    return [(gender, band, int(total)) for gender, band, total in rows]


def list_import_runs(session: Session, store_id: int | None, limit: int) -> list[ImportRun]:
    """A legutóbbi importfutások, opcionálisan egy boltra szűrve."""
    query = select(ImportRun).order_by(ImportRun.id.desc()).limit(limit)
    if store_id is not None:
        query = query.where(ImportRun.store_id == store_id)
    return list(session.scalars(query))
