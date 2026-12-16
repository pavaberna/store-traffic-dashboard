"""HTTP-kliens a kamerarendszerhez, időkorláttal és újrapróbálkozással."""

import logging
import time
from collections.abc import Callable, Sequence
from datetime import datetime

import httpx
from pydantic import BaseModel, ValidationError

from backend.domain.types import DemographicCount, DeviceReading
from backend.services.errors import CounterUnavailableError

logger = logging.getLogger("footfall.client.counter")


class _DemographicPayload(BaseModel):
    gender: str
    age_band: str
    count: int


class _SlotPayload(BaseModel):
    slot_start: datetime
    entries: int
    exits: int
    demographics: list[_DemographicPayload] = []


class _CountsPayload(BaseModel):
    device_code: str
    slots: list[_SlotPayload]


class CounterClient:
    """Lekéri egy kamera 15 perces sávjait; átmeneti hibánál korlátozottan újrapróbálkozik."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 5.0,
        backoff: Sequence[float] = (0.5, 1.0, 2.0),
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """A kliens beállítása; a ``transport`` és a ``sleep`` tesztben cserélhető."""
        self._client = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)
        self._backoff = tuple(backoff)
        self._sleep = sleep

    def fetch(self, device_code: str, start: datetime, end: datetime) -> list[DeviceReading]:
        """Egy kamera sávjai a [start, end) időszakra; végső hibánál CounterUnavailableError."""
        params = {"from": start.isoformat(), "to": end.isoformat()}
        response = self._get_with_retry(f"/sim/devices/{device_code}/counts", params)
        try:
            payload = _CountsPayload.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise CounterUnavailableError(f"Érvénytelen válasz a kamerától: {device_code}") from exc
        return [
            DeviceReading(
                slot_start=s.slot_start,
                entries=s.entries,
                exits=s.exits,
                demographics=tuple(
                    DemographicCount(d.gender, d.age_band, d.count) for d in s.demographics
                ),
            )
            for s in payload.slots
        ]

    def close(self) -> None:
        """A HTTP-kapcsolatok lezárása."""
        self._client.close()

    def _get_with_retry(self, path: str, params: dict[str, str]) -> httpx.Response:
        attempts = len(self._backoff) + 1
        for attempt in range(1, attempts + 1):
            try:
                response = self._client.get(path, params=params)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                reason = f"hálózati hiba ({type(exc).__name__})"
            else:
                if response.status_code < 400:
                    return response
                if response.status_code < 500:
                    raise CounterUnavailableError(
                        f"A kamerarendszer elutasította a kérést ({response.status_code}): {path}"
                    )
                reason = f"szerverhiba ({response.status_code})"

            if attempt == attempts:
                logger.error("A kamera nem érhető el %d próbálkozás után: %s", attempts, reason)
                raise CounterUnavailableError(f"A kamerarendszer nem érhető el: {reason}")
            delay = self._backoff[attempt - 1]
            logger.warning(
                "Újrapróbálkozás %.1f s múlva (%d/%d): %s", delay, attempt, attempts, reason
            )
            self._sleep(delay)
        raise CounterUnavailableError("A kamerarendszer nem érhető el")
