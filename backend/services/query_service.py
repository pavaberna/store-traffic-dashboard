"""Lekérdező szolgáltatás: telítettség, forgalom és demográfia egy boltra."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from backend.db.models import Store
from backend.domain.aggregation import (
    Granularity,
    TrafficBucket,
    bucket_totals,
    fill_missing_slots,
    merge_devices,
)
from backend.domain.occupancy import (
    OccupancyPolicy,
    OccupancyReport,
    compute_occupancy,
    warn_threshold,
)
from backend.domain.timeutil import local_day_bounds_utc, opening_hours_utc
from backend.repositories.stores import get_store
from backend.repositories.traffic import store_demographics, store_slots

MAX_QUERY_DAYS = 93


@dataclass(frozen=True)
class OccupancyResult:
    """A szabály eredménye a bolt adataival együtt."""

    store: Store
    day: date
    warn_threshold: int
    report: OccupancyReport


class TrafficQueryService:
    """Az adatbázisból olvas, és a tiszta domain-függvényekkel számol."""

    def __init__(self, session: Session) -> None:
        """A szolgáltatás a kérés munkamenetével dolgozik."""
        self._session = session

    def occupancy(self, store_id: int, day: date) -> OccupancyResult:
        """Egy üzleti nap telítettsége nyitástól zárásig."""
        store = get_store(self._session, store_id)
        opening, closing = opening_hours_utc(
            day, store.timezone, store.opening_time, store.closing_time
        )
        per_device = store_slots(self._session, store.id, opening, closing)
        slots = fill_missing_slots(merge_devices(per_device.values()), opening, closing)
        policy = OccupancyPolicy(capacity=store.capacity, warn_ratio=float(store.warn_ratio))
        return OccupancyResult(
            store=store,
            day=day,
            warn_threshold=warn_threshold(policy),
            report=compute_occupancy(slots, policy),
        )

    def traffic(
        self, store_id: int, date_from: date, date_to: date, granularity: Granularity
    ) -> tuple[Store, tuple[TrafficBucket, ...]]:
        """Óránkénti vagy napi forgalom egy időszakra."""
        store = get_store(self._session, store_id)
        start, end = self._period(store, date_from, date_to)
        per_device = store_slots(self._session, store.id, start, end)
        merged = merge_devices(per_device.values())
        return store, bucket_totals(merged, store.timezone, granularity)

    def demographics(
        self, store_id: int, date_from: date, date_to: date
    ) -> tuple[Store, list[tuple[str, str, int]]]:
        """A belépők nem és korcsoport szerinti összesítése egy időszakra."""
        store = get_store(self._session, store_id)
        start, end = self._period(store, date_from, date_to)
        return store, store_demographics(self._session, store.id, start, end)

    @staticmethod
    def _period(store: Store, date_from: date, date_to: date) -> tuple[datetime, datetime]:
        if date_to < date_from:
            raise ValueError("A záró dátum nem lehet korábbi a kezdő dátumnál")
        if date_to - date_from > timedelta(days=MAX_QUERY_DAYS):
            raise ValueError(f"A lekérdezett időszak legfeljebb {MAX_QUERY_DAYS} nap lehet")
        start, _ = local_day_bounds_utc(date_from, store.timezone)
        _, end = local_day_bounds_utc(date_to, store.timezone)
        return start, end
