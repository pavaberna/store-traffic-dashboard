"""A boltokhoz tartozó API-modellek."""

from datetime import time

from pydantic import BaseModel, ConfigDict, Field, field_validator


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

    capacity: int | None = Field(default=None, gt=0, examples=[60])
    warn_ratio: float | None = Field(default=None, gt=0, le=1, examples=[0.8])
    opening_time: time | None = Field(default=None, examples=["07:00"])
    closing_time: time | None = Field(default=None, examples=["21:00"])

    @field_validator("opening_time", "closing_time")
    @classmethod
    def check_quarter_hour(cls, value: time | None) -> time | None:
        """A nyitvatartás helyi idő, időzóna nélkül, 15 percre kerek időpont."""
        if value is None:
            return value
        if value.tzinfo is not None:
            raise ValueError("A nyitvatartást helyi időben, időzóna nélkül kell megadni")
        if value.minute % 15 or value.second or value.microsecond:
            raise ValueError("A nyitvatartásnak 15 percre kerek időpontnak kell lennie")
        return value
