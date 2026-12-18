"""Kameraadatok importja: lekérés, ellenőrzés, mentés egy tranzakcióban."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.db.models import Device, ImportRun
from backend.domain.timeutil import local_day_bounds_utc
from backend.domain.types import DeviceReading
from backend.domain.validation import validate_readings
from backend.repositories.stores import get_store
from backend.repositories.traffic import UpsertCounts, upsert_readings
from backend.services.counter_client import CounterClient
from backend.services.errors import CounterUnavailableError

logger = logging.getLogger("footfall.service.import")

INTERRUPTED_ERROR = "Megszakadt: a backend újraindult"


def close_interrupted_runs(session: Session, now: datetime) -> int:
    """Indításkor a korábbi folyamatból bent maradt futó importok lezárása hibásként."""
    runs = session.scalars(select(ImportRun).where(ImportRun.status == "running")).all()
    for run in runs:
        run.status = "failed"
        run.error = INTERRUPTED_ERROR
        run.finished_at = now
    session.commit()
    return len(runs)


@dataclass(frozen=True)
class ImportOutcome:
    """Egy sikeres import összesítése."""

    import_run_id: int
    store_id: int
    devices: int
    inserted: int
    updated: int
    skipped: int


class TrafficImportService:
    """Egy bolt összes kamerájának adatait importálja egy időszakra, idempotensen."""

    def __init__(
        self,
        session: Session,
        client: CounterClient,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """A szolgáltatás a kérés munkamenetével és a kamerakliensssel dolgozik."""
        self._session = session
        self._client = client
        self._clock = clock

    def run_import(self, store_id: int, date_from: date, date_to: date) -> ImportOutcome:
        """Lekéri, ellenőrzi és elmenti a sávokat; hiba esetén semmi sem mentődik."""
        store = get_store(self._session, store_id)
        start, _ = local_day_bounds_utc(date_from, store.timezone)
        _, end = local_day_bounds_utc(date_to, store.timezone)
        devices = [device for device in store.devices if device.active]
        run = self._start_run(store_id, start, end)

        try:
            fetched = {device.id: self._fetch(device, start, end) for device in devices}
            totals = UpsertCounts()
            for device_id, readings in fetched.items():
                counts = upsert_readings(self._session, device_id, readings, run.id, self._clock())
                totals.inserted += counts.inserted
                totals.updated += counts.updated
                totals.skipped += counts.skipped

            run.status = "succeeded"
            run.inserted, run.updated, run.skipped = totals.inserted, totals.updated, totals.skipped
            run.finished_at = self._clock()
            self._session.commit()
        except (CounterUnavailableError, SQLAlchemyError) as exc:
            self._session.rollback()
            self._mark_failed(run.id, exc)
            raise

        logger.info(
            "Import kész: bolt=%s, új=%d, frissített=%d, kihagyott=%d",
            store.code,
            totals.inserted,
            totals.updated,
            totals.skipped,
        )
        return ImportOutcome(
            import_run_id=run.id,
            store_id=store_id,
            devices=len(devices),
            inserted=totals.inserted,
            updated=totals.updated,
            skipped=totals.skipped,
        )

    def _fetch(self, device: Device, start: datetime, end: datetime) -> list[DeviceReading]:
        readings = self._client.fetch(device.code, start, end)
        try:
            validate_readings(readings)
        except ValueError as exc:
            raise CounterUnavailableError(f"Érvénytelen kameraadat ({device.code}): {exc}") from exc
        return readings

    def _start_run(self, store_id: int, start: datetime, end: datetime) -> ImportRun:
        run = ImportRun(
            store_id=store_id,
            period_from=start,
            period_to=end,
            started_at=self._clock(),
            status="running",
        )
        self._session.add(run)
        self._session.commit()
        return run

    def _mark_failed(self, run_id: int, exc: Exception) -> None:
        try:
            run = self._session.get(ImportRun, run_id)
            if run is not None:
                run.status = "failed"
                run.error = str(exc)[:500]
                run.finished_at = self._clock()
                self._session.commit()
        except SQLAlchemyError:
            self._session.rollback()
            logger.exception("Az import hibás állapotát sem sikerült rögzíteni")
        logger.error("Sikertelen import (futás=%d): %s", run_id, exc)
