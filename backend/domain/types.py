"""A domain közös adattípusai."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

SLOT = timedelta(minutes=15)

Gender = Literal["female", "male"]
GENDERS: tuple[Gender, ...] = ("female", "male")
AGE_BANDS: tuple[str, ...] = ("0-17", "18-29", "30-44", "45-59", "60+")


@dataclass(frozen=True)
class SlotCount:
    """Egy 15 perces sáv belépései és kilépései."""

    slot_start: datetime
    entries: int
    exits: int


@dataclass(frozen=True)
class DemographicCount:
    """Egy sávban adott nemű és korcsoportú belépők száma."""

    gender: Gender
    age_band: str
    count: int


@dataclass(frozen=True)
class DeviceReading:
    """Egy kamera egy sávja demográfiai bontással, ahogy az eszköz küldi."""

    slot_start: datetime
    entries: int
    exits: int
    demographics: tuple[DemographicCount, ...]
