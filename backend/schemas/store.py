"""A boltokhoz tartozó API-modellek."""

from datetime import time

from pydantic import BaseModel, ConfigDict, Field


class DeviceOut(BaseModel):
    """Egy bejárati kamera."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    label: str
    active: bool


class StoreOut(BaseModel):
    """Egy bolt a kameráival."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    timezone: str
    capacity: int
    warn_ratio: float
    opening_time: time
    closing_time: time
    devices: list[DeviceOut]


class StoreUpdate(BaseModel):
    """A bolt módosítható beállításai; csak a megadott mezők változnak."""

    capacity: int | None = Field(default=None, gt=0)
    warn_ratio: float | None = Field(default=None, gt=0, le=1)
    opening_time: time | None = None
    closing_time: time | None = None
