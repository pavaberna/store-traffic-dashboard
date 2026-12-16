"""Az importhoz tartozó API-modellek."""

from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

MAX_IMPORT_DAYS = 31


class ImportRequest(BaseModel):
    """Import kérése egy boltra, üzleti napokban (zárt intervallum)."""

    store_id: int
    date_from: date
    date_to: date

    @model_validator(mode="after")
    def check_period(self) -> ImportRequest:
        """A záró dátum nem lehet korábbi, és az időszak legfeljebb 31 nap."""
        if self.date_to < self.date_from:
            raise ValueError("A date_to nem lehet korábbi a date_from értéknél")
        if self.date_to - self.date_from >= timedelta(days=MAX_IMPORT_DAYS):
            raise ValueError(f"Egyszerre legfeljebb {MAX_IMPORT_DAYS} nap importálható")
        return self


class ImportResult(BaseModel):
    """Egy sikeres import eredménye."""

    import_run_id: int
    store_id: int
    devices: int
    inserted: int
    updated: int
    skipped: int
    status: Literal["succeeded"] = "succeeded"


class ImportRunOut(BaseModel):
    """Egy korábbi importfutás."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    period_from: datetime
    period_to: datetime
    started_at: datetime
    finished_at: datetime | None
    status: str
    inserted: int
    updated: int
    skipped: int
    error: str | None
