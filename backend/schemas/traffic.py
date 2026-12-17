"""A forgalmi, telítettségi és demográfiai lekérdezések API-modelljei."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class SlotOccupancyOut(BaseModel):
    """Egy sáv becsült létszáma és szintje."""

    slot_start: datetime
    occupancy: int
    level: Literal["ok", "warning", "critical"]
    inconsistent: bool


class AlertWindowOut(BaseModel):
    """Egy riasztási időszak."""

    start: datetime
    end: datetime
    level: Literal["warning", "critical"]
    peak: int


class OccupancyOut(BaseModel):
    """A telítettségi szabály eredménye egy üzleti napra."""

    store_id: int
    date: date
    capacity: int
    warn_threshold: int
    peak: int
    peak_at: datetime | None
    residual_at_close: int
    inconsistent_slots: int
    slots: list[SlotOccupancyOut]
    alerts: list[AlertWindowOut]


class DaySummaryOut(BaseModel):
    """Egy nap telítettségének összefoglalója."""

    day: date
    has_data: bool
    peak: int
    peak_at: datetime | None
    level: Literal["ok", "warning", "critical"]
    alert_count: int
    alert_minutes: int
    inconsistent_slots: int


class OccupancySummaryOut(BaseModel):
    """Napi telítettségi összefoglalók egy időszakra."""

    store_id: int
    capacity: int
    warn_threshold: int
    days: list[DaySummaryOut]


class DataRangeOut(BaseModel):
    """Az első és az utolsó nap, amelyre a boltnak van adata, és az utolsó sáv vége (UTC)."""

    store_id: int
    first_day: date | None
    last_day: date | None
    data_until: datetime | None


class TrafficBucketOut(BaseModel):
    """Egy óra, nap vagy hét forgalma (helyi időben)."""

    start: datetime
    entries: int
    exits: int


class TrafficSeries(BaseModel):
    """Forgalmi idősor egy boltra."""

    store_id: int
    granularity: Literal["hour", "day", "week"]
    buckets: list[TrafficBucketOut]


class DemographicGroupOut(BaseModel):
    """Egy nem–korcsoport páros belépőinek száma."""

    gender: str
    age_band: str
    count: int


class DemographicsOut(BaseModel):
    """A belépők demográfiai bontása egy időszakra."""

    store_id: int
    date_from: date
    date_to: date
    total: int
    groups: list[DemographicGroupOut]
