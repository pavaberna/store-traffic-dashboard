"""A szimulált eszköz-API: úgy viselkedik, mint egy valódi kamera-gateway."""

import logging
import random
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.config import get_settings
from backend.domain.types import SLOT
from backend.domain.validation import is_aware
from backend.simulator.catalog import find_device
from backend.simulator.generator import generate_day

logger = logging.getLogger("footfall.sim")

router = APIRouter(prefix="/sim", tags=["simulator"])

MAX_RANGE = timedelta(days=31)


class DemographicOut(BaseModel):
    """Egy nem–korcsoport páros belépőinek száma."""

    gender: str
    age_band: str
    count: int


class SimSlotOut(BaseModel):
    """Egy sáv a szimulátor válaszában."""

    slot_start: datetime
    entries: int
    exits: int
    demographics: list[DemographicOut]


class SimCountsOut(BaseModel):
    """A szimulátor válasza egy eszközre és időszakra."""

    device_code: str
    slot_minutes: int
    generated_at: datetime
    slots: list[SimSlotOut]


@router.get("/devices/{device_code}/counts", response_model=SimCountsOut)
def device_counts(
    device_code: str,
    from_: Annotated[datetime, Query(alias="from")],
    to: Annotated[datetime, Query()],
) -> SimCountsOut:
    """Egy eszköz már lezárult 15 perces sávjai a [from, to) időszakra (jövőbeli sáv nincs)."""
    settings = get_settings()
    if settings.sim_latency_ms > 0:
        time.sleep(settings.sim_latency_ms / 1000)
    if random.random() < settings.sim_failure_rate:
        logger.warning("Szimulált eszközhiba (503): %s", device_code)
        raise HTTPException(status_code=503, detail="A számlálóeszköz átmenetileg nem elérhető")

    found = find_device(device_code)
    if found is None:
        raise HTTPException(status_code=404, detail=f"Ismeretlen eszköz: {device_code}")
    if not (is_aware(from_) and is_aware(to)):
        raise HTTPException(
            status_code=422, detail="A from és to paraméternek időzónát kell tartalmaznia"
        )
    if from_ >= to:
        raise HTTPException(
            status_code=422, detail="A from időpontnak korábbinak kell lennie, mint a to"
        )
    if to - from_ > MAX_RANGE:
        raise HTTPException(status_code=422, detail="Az időszak legfeljebb 31 nap lehet")

    store, device = found
    zone = ZoneInfo(store.timezone)
    first_day = from_.astimezone(zone).date()
    last_day = to.astimezone(zone).date()
    now = datetime.now(UTC)
    days = (first_day + timedelta(days=i) for i in range((last_day - first_day).days + 1))
    slots = [
        slot
        for day in days
        for slot in generate_day(store, device, day, settings.sim_seed, settings.sim_anomaly_rate)
        if from_ <= slot.slot_start < to and slot.slot_start + SLOT <= now
    ]

    return SimCountsOut(
        device_code=device_code,
        slot_minutes=15,
        generated_at=now,
        slots=[
            SimSlotOut(
                slot_start=s.slot_start,
                entries=s.entries,
                exits=s.exits,
                demographics=[DemographicOut(**vars(d)) for d in s.demographics],
            )
            for s in slots
        ],
    )
