"""HTTP-kliens a FootfallWatch backendhez: időkorlát és érthető hibák."""

import logging
from datetime import date
from typing import Any

import httpx

logger = logging.getLogger("footfall.frontend")


class ApiError(Exception):
    """A backend hívása nem sikerült; az üzenet a felhasználónak szól."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        """Hibaüzenet és opcionális HTTP-státuszkód."""
        super().__init__(message)
        self.status_code = status_code


class MaintenanceError(ApiError):
    """A backend karbantartás miatt nem fogad írást (503)."""


class ApiClient:
    """A backend REST API-jának hívásai; minden hívás 10 s időkorláttal fut."""

    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        """A kliens a megadott backend-címhez kapcsolódik."""
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)

    def health(self) -> dict[str, Any]:
        """A backend állapota (él-e, karbantartási mód)."""
        return self._request("GET", "/health")

    def stores(self) -> list[dict[str, Any]]:
        """A boltok listája."""
        return self._request("GET", "/api/stores")

    def occupancy(self, store_id: int, day: date) -> dict[str, Any]:
        """A telítettség egy napra."""
        return self._request(
            "GET", f"/api/stores/{store_id}/occupancy", params={"date": day.isoformat()}
        )

    def occupancy_summary(self, store_id: int, date_from: date, date_to: date) -> dict[str, Any]:
        """Napi telítettségi összefoglaló egy időszakra."""
        params = {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}
        return self._request("GET", f"/api/stores/{store_id}/occupancy-summary", params=params)

    def data_range(self, store_id: int) -> dict[str, Any]:
        """Az első és az utolsó nap, amelyre van adat."""
        return self._request("GET", f"/api/stores/{store_id}/data-range")

    def traffic(
        self, store_id: int, date_from: date, date_to: date, granularity: str
    ) -> dict[str, Any]:
        """Óránkénti, napi vagy heti forgalom."""
        params = {
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "granularity": granularity,
        }
        return self._request("GET", f"/api/stores/{store_id}/traffic", params=params)

    def demographics(self, store_id: int, date_from: date, date_to: date) -> dict[str, Any]:
        """A belépők nem és korcsoport szerinti bontása."""
        params = {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}
        return self._request("GET", f"/api/stores/{store_id}/demographics", params=params)

    def imports(self, store_id: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """A korábbi importok."""
        params: dict[str, Any] = {"limit": limit}
        if store_id is not None:
            params["store_id"] = store_id
        return self._request("GET", "/api/imports", params=params)

    def start_import(self, store_id: int, date_from: date, date_to: date) -> dict[str, Any]:
        """Import indítása."""
        body = {
            "store_id": store_id,
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
        }
        return self._request("POST", "/api/imports", json=body)

    def update_store(self, store_id: int, changes: dict[str, Any]) -> dict[str, Any]:
        """Boltbeállítások módosítása."""
        return self._request("PATCH", f"/api/stores/{store_id}", json=changes)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            logger.error("Időtúllépés: %s %s", method, path)
            raise ApiError("A backend nem válaszolt időben. Próbáld újra később.") from exc
        except httpx.TransportError as exc:
            logger.error("Kapcsolati hiba: %s %s – %s", method, path, type(exc).__name__)
            raise ApiError("Nem sikerült kapcsolódni a backendhez.") from exc

        if response.status_code == 503:
            raise MaintenanceError(
                "A rendszer karbantartás alatt áll, az adatmódosítás átmenetileg nem lehetséges.",
                503,
            )
        if response.status_code >= 400:
            raise ApiError(_error_message(response), response.status_code)
        return response.json()


def _error_message(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, list):
        detail = "; ".join(str(item.get("msg", item)) for item in detail)
    return f"Hiba ({response.status_code}): {detail or 'ismeretlen hiba'}"
