"""Lekérdező végpontok: telítettség, forgalom és demográfia."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.api.deps import get_session
from backend.domain.occupancy import warn_threshold
from backend.schemas.traffic import (
    AlertWindowOut,
    DataRangeOut,
    DaySummaryOut,
    DemographicGroupOut,
    DemographicsOut,
    OccupancyOut,
    OccupancySummaryOut,
    SlotOccupancyOut,
    TrafficBucketOut,
    TrafficSeries,
)
from backend.services.query_service import TrafficQueryService

router = APIRouter(prefix="/api/stores", tags=["traffic"])

SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/{store_id}/occupancy", response_model=OccupancyOut)
def read_occupancy(
    store_id: int, day: Annotated[date, Query(alias="date")], session: SessionDep
) -> OccupancyOut:
    """A telítettségi szabály eredménye egy üzleti napra."""
    result = TrafficQueryService(session).occupancy(store_id, day)
    report = result.report
    return OccupancyOut(
        store_id=result.store.id,
        date=result.day,
        capacity=result.store.capacity,
        warn_threshold=result.warn_threshold,
        peak=report.peak,
        peak_at=report.peak_at,
        residual_at_close=report.residual_at_close,
        inconsistent_slots=report.inconsistent_slots,
        slots=[SlotOccupancyOut(**vars(s)) for s in report.slots],
        alerts=[AlertWindowOut(**vars(a)) for a in report.alerts],
    )


@router.get("/{store_id}/occupancy-summary", response_model=OccupancySummaryOut)
def read_occupancy_summary(
    store_id: int, date_from: date, date_to: date, session: SessionDep
) -> OccupancySummaryOut:
    """Napi csúcs, legrosszabb szint és riasztások egy időszak minden napjára."""
    store, policy, days = TrafficQueryService(session).occupancy_summary(
        store_id, date_from, date_to
    )
    return OccupancySummaryOut(
        store_id=store.id,
        capacity=policy.capacity,
        warn_threshold=warn_threshold(policy),
        days=[DaySummaryOut(**vars(d)) for d in days],
    )


@router.get("/{store_id}/data-range", response_model=DataRangeOut)
def read_data_range(store_id: int, session: SessionDep) -> DataRangeOut:
    """Melyik naptól melyik napig van adat a boltra."""
    store, first_day, last_day, data_until = TrafficQueryService(session).data_range(store_id)
    return DataRangeOut(
        store_id=store.id, first_day=first_day, last_day=last_day, data_until=data_until
    )


@router.get("/{store_id}/traffic", response_model=TrafficSeries)
def read_traffic(
    store_id: int,
    date_from: date,
    date_to: date,
    session: SessionDep,
    granularity: Literal["hour", "day", "week"] = "day",
) -> TrafficSeries:
    """Óránkénti, napi vagy heti belépő- és kilépőszámok egy időszakra."""
    store, buckets = TrafficQueryService(session).traffic(store_id, date_from, date_to, granularity)
    return TrafficSeries(
        store_id=store.id,
        granularity=granularity,
        buckets=[TrafficBucketOut(**vars(b)) for b in buckets],
    )


@router.get("/{store_id}/demographics", response_model=DemographicsOut)
def read_demographics(
    store_id: int, date_from: date, date_to: date, session: SessionDep
) -> DemographicsOut:
    """A belépők nem és korcsoport szerinti bontása egy időszakra."""
    store, groups = TrafficQueryService(session).demographics(store_id, date_from, date_to)
    return DemographicsOut(
        store_id=store.id,
        date_from=date_from,
        date_to=date_to,
        total=sum(count for _, _, count in groups),
        groups=[DemographicGroupOut(gender=g, age_band=a, count=c) for g, a, c in groups],
    )
