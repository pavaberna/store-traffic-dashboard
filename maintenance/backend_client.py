"""A futó backend token-védett karbantartási végpontjainak aszinkron kliense."""

import logging
from datetime import date
from typing import Any

import httpx

logger = logging.getLogger("footfall.maintenance.backend")


class BackendError(RuntimeError):
    """A backend nem érhető el, vagy váratlan választ adott."""


class BackendClient:
    """Állapot, ujjlenyomat, próbaírás és az írástiltás ellenőrzése."""

    def __init__(
        self,
        base_url: str,
        token: str,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 90.0,
    ) -> None:
        """HTTP kliens a backend címére; a token csak fejlécben utazik."""
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"X-Maintenance-Token": token},
            timeout=timeout_seconds,
            transport=transport,
        )

    async def __aenter__(self) -> BackendClient:
        """Aszinkron környezetkezelő."""
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """A kapcsolatok lezárása."""
        await self._client.aclose()

    async def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.TransportError as exc:
            raise BackendError(f"A backend nem érhető el ({type(exc).__name__})") from exc
        if response.status_code == 401:
            raise BackendError("A backend elutasította a karbantartási tokent (401)")
        if response.status_code >= 400:
            raise BackendError(f"Backend hiba: {method} {path} -> {response.status_code}")
        return response.json()

    async def health(self) -> dict[str, Any]:
        """Nyilvános állapot (verzió, karbantartási mód)."""
        return await self._json("GET", "/health")

    async def status(self) -> dict[str, Any]:
        """Karbantartási mód, futó írások és importok, adatbázis-elérhetőség."""
        return await self._json("GET", "/internal/maintenance/status")

    async def fingerprint(self, reference_date: date) -> dict[str, Any]:
        """Az aktív adatbázis ujjlenyomata a backenden keresztül."""
        return await self._json(
            "GET",
            "/internal/maintenance/fingerprint",
            params={"reference_date": reference_date.isoformat()},
        )

    async def probe(self, run_id: str) -> dict[str, Any]:
        """Próbaírás és visszaolvasás (karbantartási módban is működik)."""
        return await self._json("POST", "/internal/maintenance/probe", json={"run_id": run_id})

    async def writes_blocked(self) -> bool:
        """Igaz, ha egy szokásos írás 503-at kap (a kérés semmit nem módosít)."""
        try:
            response = await self._client.patch("/api/stores/0", json={})
        except httpx.TransportError as exc:
            raise BackendError(f"A backend nem érhető el ({type(exc).__name__})") from exc
        return response.status_code == 503
