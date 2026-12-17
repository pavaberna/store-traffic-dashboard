"""A szimulátor egység- és API-tesztjei."""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.domain.timeutil import opening_hours_utc
from backend.main import app
from backend.simulator.catalog import STORES
from backend.simulator.generator import generate_day

STORE = STORES[0]
DEVICE = STORE.devices[0]
DAY = date(2026, 11, 7)


def test_generate_day_is_deterministic() -> None:
    """Ugyanarra az eszközre, napra és seedre kétszer ugyanazt adja."""
    assert generate_day(STORE, DEVICE, DAY, seed=42) == generate_day(STORE, DEVICE, DAY, seed=42)


def test_different_seed_gives_different_day() -> None:
    """Más seed más forgalmat ad."""
    assert generate_day(STORE, DEVICE, DAY, seed=1) != generate_day(STORE, DEVICE, DAY, seed=2)


@pytest.mark.parametrize("store", STORES, ids=lambda s: s.code)
def test_generated_day_is_consistent(store) -> None:
    """Csak nyitvatartásban van sáv, nincs negatív érték, záráskor mindenki kiment."""
    device = store.devices[0]
    slots = generate_day(store, device, DAY, seed=7, anomaly_rate=0.0)
    opening, closing = opening_hours_utc(DAY, store.timezone, store.opening, store.closing)

    assert slots
    assert all(opening <= s.slot_start < closing for s in slots)
    assert all(s.entries >= 0 and s.exits >= 0 for s in slots)
    assert sum(s.entries for s in slots) == sum(s.exits for s in slots)


def test_demographics_add_up_to_entries() -> None:
    """Minden sávban a demográfiai bontás összege megegyezik a belépők számával."""
    slots = generate_day(STORE, DEVICE, DAY, seed=7)

    assert all(sum(d.count for d in s.demographics) == s.entries for s in slots)


def test_anomalies_add_extra_exits() -> None:
    """Anomáliával több a kilépés, mint a belépés (szenzorhiba imitálása)."""
    slots = generate_day(STORE, DEVICE, DAY, seed=7, anomaly_rate=1.0)

    assert sum(s.exits for s in slots) > sum(s.entries for s in slots)


def test_counts_endpoint_returns_slots() -> None:
    """A szimulátor végpontja 200-at ad, a sávok a kért időszakba esnek."""
    start = datetime(2026, 11, 7, 6, 0, tzinfo=UTC)
    end = datetime(2026, 11, 7, 8, 0, tzinfo=UTC)

    with TestClient(app) as client:
        response = client.get(
            f"/sim/devices/{DEVICE.code}/counts",
            params={"from": start.isoformat(), "to": end.isoformat()},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["device_code"] == DEVICE.code
    assert len(body["slots"]) == 8


def test_counts_endpoint_omits_unfinished_slots() -> None:
    """A még le nem zárult (jövőbeli) sávokat a kamera nem adja vissza."""
    now = datetime.now(UTC)
    start = (now - timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)

    with TestClient(app) as client:
        response = client.get(
            f"/sim/devices/{DEVICE.code}/counts",
            params={"from": start.isoformat(), "to": (start + timedelta(days=1)).isoformat()},
        )

    assert response.status_code == 200
    ends = [
        datetime.fromisoformat(s["slot_start"]) + timedelta(minutes=15)
        for s in response.json()["slots"]
    ]
    assert all(end <= now for end in ends)


@pytest.mark.parametrize(
    ("device_code", "params", "status"),
    [
        pytest.param(
            "NINCS-ILYEN",
            {"from": "2026-11-07T06:00:00+00:00", "to": "2026-11-07T08:00:00+00:00"},
            404,
            id="ismeretlen_eszkoz",
        ),
        pytest.param(
            DEVICE.code,
            {"from": "2026-11-07T08:00:00+00:00", "to": "2026-11-07T06:00:00+00:00"},
            422,
            id="forditott_idoszak",
        ),
        pytest.param(
            DEVICE.code,
            {"from": "2026-11-07T06:00:00", "to": "2026-11-07T08:00:00"},
            422,
            id="idozona_nelkul",
        ),
        pytest.param(
            DEVICE.code,
            {"from": "2026-10-01T00:00:00+00:00", "to": "2026-11-07T00:00:00+00:00"},
            422,
            id="tul_hosszu_idoszak",
        ),
    ],
)
def test_counts_endpoint_rejects_bad_requests(device_code: str, params: dict, status: int) -> None:
    """Hibás kérésekre a megfelelő hibakód jön vissza."""
    with TestClient(app) as client:
        response = client.get(f"/sim/devices/{device_code}/counts", params=params)

    assert response.status_code == status
