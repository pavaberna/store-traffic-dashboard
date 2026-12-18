"""Aszinkron Render API kliens korlátos újrapróbálással és típusos hibákkal."""

import asyncio
import logging
from typing import Any

import httpx

logger = logging.getLogger("footfall.maintenance.render")

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class ProviderError(RuntimeError):
    """A szolgáltató hibát adott, vagy az újrapróbálások elfogytak."""


class AuthError(ProviderError):
    """Hiányzó vagy elégtelen jogosultság; erre soha nem indul csere."""


class QuotaError(ProviderError):
    """Kvóta- vagy fizetési korlát; erre soha nem indul magasabb csomag."""


class UncertainError(ProviderError):
    """Nem ismételhető kérés közben szakadt meg a kapcsolat: az eredmény bizonytalan."""


class RenderClient:
    """A Render API szükséges végpontjai; a kulcsot csak a fejlécben használja."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.render.com/v1",
        transport: httpx.AsyncBaseTransport | None = None,
        max_attempts: int = 4,
        backoff_seconds: float = 2.0,
        timeout_seconds: float = 30.0,
    ) -> None:
        """HTTP kliens beállítása; a transport tesztben helyettesíthető."""
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            timeout=timeout_seconds,
            transport=transport,
        )
        self._max_attempts = max_attempts
        self._backoff = backoff_seconds

    async def __aenter__(self) -> RenderClient:
        """Aszinkron környezetkezelő."""
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """A kapcsolatok lezárása."""
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        idempotent: bool = True,
        allow_404: bool = False,
        **kwargs: Any,
    ) -> httpx.Response | None:
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._client.request(method, path, **kwargs)
            except httpx.TransportError as exc:
                if not idempotent:
                    raise UncertainError(
                        f"Kapcsolati hiba a {method} kérés közben, az eredmény bizonytalan"
                    ) from exc
                logger.warning(
                    "Render API kapcsolati hiba (%s), próbálkozás %d/%d",
                    type(exc).__name__,
                    attempt,
                    self._max_attempts,
                )
            else:
                status = response.status_code
                if status in (401, 403):
                    raise AuthError(f"Render API: hiányzó jogosultság ({status})")
                if status == 402:
                    raise QuotaError("Render API: fizetési vagy kvótakorlát (402)")
                if status == 404 and allow_404:
                    return None
                if status in RETRY_STATUSES and (idempotent or status == 429):
                    logger.warning(
                        "Render API átmeneti hiba (%d), próbálkozás %d/%d",
                        status,
                        attempt,
                        self._max_attempts,
                    )
                elif status >= 400:
                    raise _client_error(response)
                else:
                    return response
            if attempt < self._max_attempts:
                await asyncio.sleep(self._backoff * attempt)
        raise ProviderError(f"Render API: {self._max_attempts} próbálkozás után sem sikerült")

    async def get_postgres(self, postgres_id: str) -> dict[str, Any] | None:
        """Egy adatbázis adatai; None, ha nem létezik."""
        response = await self._request("GET", f"/postgres/{postgres_id}", allow_404=True)
        return response.json() if response is not None else None

    async def find_postgres_by_name(self, name: str, owner_id: str) -> list[dict[str, Any]]:
        """Adott nevű adatbázisok a tulajdonosnál (bizonytalan létrehozás egyeztetéséhez)."""
        response = await self._request(
            "GET", "/postgres", params={"name": name, "ownerId": owner_id, "limit": 100}
        )
        items = response.json() if response is not None else []
        return [item["postgres"] for item in items if item["postgres"].get("name") == name]

    async def create_postgres(self, body: dict[str, Any]) -> dict[str, Any]:
        """Új adatbázis létrehozása; kapcsolati hibánál nem ismétel, hanem UncertainError."""
        response = await self._request("POST", "/postgres", json=body, idempotent=False)
        if response is None:
            raise ProviderError("Render API: üres válasz a létrehozásra")
        return response.json()

    async def delete_postgres(self, postgres_id: str) -> bool:
        """Adatbázis törlése; False, ha már nem létezett."""
        response = await self._request("DELETE", f"/postgres/{postgres_id}", allow_404=True)
        return response is not None

    async def connection_info(self, postgres_id: str) -> dict[str, str]:
        """Kapcsolódási adatok (titkot tartalmaz, csak memóriában használható)."""
        response = await self._request("GET", f"/postgres/{postgres_id}/connection-info")
        if response is None:
            raise ProviderError("Render API: hiányzó kapcsolódási adatok")
        return response.json()

    async def get_service(self, service_id: str) -> dict[str, Any]:
        """A webszolgáltatás adatai (jogosultság-ellenőrzéshez)."""
        response = await self._request("GET", f"/services/{service_id}")
        if response is None:
            raise ProviderError("Render API: a szolgáltatás nem található")
        return response.json()

    async def update_env_var(self, service_id: str, key: str, value: str) -> None:
        """Egyetlen környezeti változó beállítása; a többi változatlan marad."""
        await self._request(
            "PUT", f"/services/{service_id}/env-vars/{key}", json={"value": value}
        )

    async def trigger_deploy(self, service_id: str) -> str | None:
        """Új telepítés indítása; a telepítés azonosítója, ha a válasz tartalmazza."""
        response = await self._request(
            "POST",
            f"/services/{service_id}/deploys",
            json={"clearCache": "do_not_clear"},
            idempotent=False,
        )
        if response is None or response.status_code == 202 or not response.content:
            return None
        return response.json().get("id")

    async def get_deploy(self, service_id: str, deploy_id: str) -> dict[str, Any]:
        """Egy telepítés állapota."""
        response = await self._request("GET", f"/services/{service_id}/deploys/{deploy_id}")
        if response is None:
            raise ProviderError("Render API: a telepítés nem található")
        return response.json()

    async def latest_deploy(self, service_id: str) -> dict[str, Any] | None:
        """A legutóbbi telepítés (ha a telepítés indítása nem adott azonosítót)."""
        response = await self._request(
            "GET", f"/services/{service_id}/deploys", params={"limit": 1}
        )
        items = response.json() if response is not None else []
        return items[0]["deploy"] if items else None


def _client_error(response: httpx.Response) -> ProviderError:
    try:
        message = str(response.json().get("message", ""))[:200]
    except ValueError:
        message = ""
    lowered = message.lower()
    if any(word in lowered for word in ("limit", "quota", "payment", "billing")):
        return QuotaError(f"Render API kvótakorlát ({response.status_code}): {message}")
    return ProviderError(f"Render API hiba ({response.status_code}): {message}")
