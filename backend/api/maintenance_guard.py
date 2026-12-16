"""Karbantartási mód: az alkalmazási írások tiltása és a folyamatban lévő írások számlálása."""

import logging
import threading
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

logger = logging.getLogger("footfall.api.maintenance")

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def is_application_write(request: Request) -> bool:
    """Igaz, ha a kérés az /api alatti adatmódosítás."""
    path = request.url.path
    return request.method in WRITE_METHODS and (path == "/api" or path.startswith("/api/"))


class MaintenanceGuard:
    """Middleware: karbantartásban 503-mal tiltja az írásokat, és számolja a futókat."""

    def __init__(self, is_enabled: Callable[[], bool], retry_after_seconds: int = 300) -> None:
        """Az ``is_enabled`` minden kérésnél megmondja, be van-e kapcsolva a karbantartás."""
        self._is_enabled = is_enabled
        self._retry_after = retry_after_seconds
        self._lock = threading.Lock()
        self._in_flight = 0

    @property
    def in_flight_writes(self) -> int:
        """A jelenleg futó alkalmazási írások száma."""
        with self._lock:
            return self._in_flight

    async def __call__(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Írást tilt vagy átenged; az átengedett írásokat a futás idejére számolja."""
        if not is_application_write(request):
            return await call_next(request)
        if self._is_enabled():
            logger.warning(
                "Írás elutasítva karbantartás miatt: %s %s", request.method, request.url.path
            )
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "Karbantartás miatt az adatmódosítás átmenetileg nem lehetséges"
                },
                headers={"Retry-After": str(self._retry_after)},
            )
        with self._lock:
            self._in_flight += 1
        try:
            return await call_next(request)
        finally:
            with self._lock:
                self._in_flight -= 1
