"""Gyorsítótárazott adatbetöltés a backendből és a közös hibakezelés."""

import os
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import pandas as pd
import streamlit as st

from api_client import ApiClient, ApiError, MaintenanceError


def api_base_url() -> str:
    """A backend címe a Streamlit secrets-ből vagy környezeti változóból."""
    try:
        url = st.secrets.get("API_BASE_URL")
    except FileNotFoundError, KeyError, st.errors.StreamlitSecretNotFoundError:
        url = None
    return url or os.environ.get("API_BASE_URL", "http://localhost:8000")


@st.cache_resource
def get_client() -> ApiClient:
    """Egyetlen közös API-kliens az alkalmazásnak."""
    return ApiClient(api_base_url())


def safe[T](call: Callable[[], T]) -> T | None:
    """A hívás eredménye, vagy hiba esetén érthető üzenet a felületen és None."""
    try:
        return call()
    except MaintenanceError as exc:
        st.warning(str(exc))
    except ApiError as exc:
        st.error(str(exc))
    return None


def clear_cache() -> None:
    """Adatmódosítás után a tárolt lekérdezések érvénytelenítése."""
    st.cache_data.clear()


@st.cache_data(ttl=60, show_spinner=False)
def load_stores() -> list[dict[str, Any]]:
    """Boltok (60 másodpercig tárolva)."""
    return get_client().stores()


@st.cache_data(ttl=30, show_spinner=False)
def load_occupancy(store_id: int, day: date) -> dict[str, Any]:
    """Telítettség egy napra."""
    return get_client().occupancy(store_id, day)


@st.cache_data(ttl=60, show_spinner=False)
def load_occupancy_summary(store_id: int, date_from: date, date_to: date) -> dict[str, Any]:
    """Napi telítettségi összefoglaló egy időszakra."""
    return get_client().occupancy_summary(store_id, date_from, date_to)


@st.cache_data(ttl=30, show_spinner=False)
def load_data_until(store_id: int) -> datetime | None:
    """Az utolsó mentett negyedóra vége (UTC), adat nélkül None."""
    until = get_client().data_range(store_id).get("data_until")
    return datetime.fromisoformat(until) if until else None


@st.cache_data(ttl=30, show_spinner=False)
def load_data_range(store_id: int) -> tuple[date | None, date | None]:
    """Az első és az utolsó nap, amelyre a boltnak van adata."""
    body = get_client().data_range(store_id)
    first, last = body["first_day"], body["last_day"]
    return (
        date.fromisoformat(first) if first else None,
        date.fromisoformat(last) if last else None,
    )


@st.cache_data(ttl=30, show_spinner=False)
def load_traffic(store_id: int, date_from: date, date_to: date, granularity: str) -> pd.DataFrame:
    """Forgalom táblázatként, helyi időben."""
    body = get_client().traffic(store_id, date_from, date_to, granularity)
    frame = pd.DataFrame(body["buckets"], columns=["start", "entries", "exits"])
    if not frame.empty:
        frame["start"] = pd.to_datetime(frame["start"].str[:19])
    return frame


@st.cache_data(ttl=30, show_spinner=False)
def load_demographics(store_id: int, date_from: date, date_to: date) -> dict[str, Any]:
    """Demográfiai bontás."""
    return get_client().demographics(store_id, date_from, date_to)


@st.cache_data(ttl=60, show_spinner=False)
def load_imports(store_id: int | None) -> list[dict[str, Any]]:
    """A legutóbbi importok."""
    return get_client().imports(store_id)
