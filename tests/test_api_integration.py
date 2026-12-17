"""API-integrációs teszt: kérés → feldolgozás → tesztadatbázis → válasz.

A kamerarendszer helyett egy rögzített válasz érkezik: a tesztbolt 2026-11-02-i napja
10:00–11:00 helyi idő (09:00–10:00 UTC), az A teszteset számaival.
Elvárt létszám kézzel: 5, 8, 10, 4 → ok, warning, critical, ok; riasztás 09:15–09:45 UTC.
"""

from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.db.models import ImportRun, Store, TrafficDemographic, TrafficRecord

DAY = "2026-11-02"

CAMERA_SLOTS = [
    {"slot_start": "2026-11-02T09:00:00Z", "entries": 5, "exits": 0},
    {"slot_start": "2026-11-02T09:15:00Z", "entries": 4, "exits": 1},
    {"slot_start": "2026-11-02T09:30:00Z", "entries": 3, "exits": 1},
    {"slot_start": "2026-11-02T09:45:00Z", "entries": 0, "exits": 6},
]


def camera_ok(request: httpx.Request) -> httpx.Response:
    """Rögzített kameraválasz; minden belépő nő, 30–44 év."""
    slots = [
        {
            **slot,
            "demographics": [{"gender": "female", "age_band": "30-44", "count": slot["entries"]}],
        }
        if slot["entries"]
        else {**slot, "demographics": []}
        for slot in CAMERA_SLOTS
    ]
    return httpx.Response(200, json={"device_code": "TEST-E1", "slot_minutes": 15, "slots": slots})


def camera_down(request: httpx.Request) -> httpx.Response:
    """A kamerarendszer folyamatosan 503-at ad."""
    return httpx.Response(503, json={"detail": "nem elérhető"})


def count_rows(session_factory: sessionmaker[Session], model: type) -> int:
    """Egy tábla sorainak száma közvetlen lekérdezéssel."""
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model))


def test_import_then_occupancy(
    make_client: Callable, session_factory: sessionmaker[Session], test_store: Store
) -> None:
    """Import → adatbázis → az ismételt import nem duplikál → a telítettség a kézi számítás."""
    client: TestClient = make_client(camera_ok)
    request = {"store_id": test_store.id, "date_from": DAY, "date_to": DAY}

    first = client.post("/api/imports", json=request)
    assert first.status_code == 201
    assert first.json()["inserted"] == 4
    assert count_rows(session_factory, TrafficRecord) == 4
    assert count_rows(session_factory, TrafficDemographic) == 3

    second = client.post("/api/imports", json=request)
    assert second.status_code == 201
    assert second.json()["inserted"] == 0
    assert second.json()["skipped"] == 4
    assert count_rows(session_factory, TrafficRecord) == 4

    occupancy = client.get(f"/api/stores/{test_store.id}/occupancy", params={"date": DAY})
    assert occupancy.status_code == 200
    body = occupancy.json()
    assert [s["occupancy"] for s in body["slots"]] == [5, 8, 10, 4]
    assert [s["level"] for s in body["slots"]] == ["ok", "warning", "critical", "ok"]
    assert body["warn_threshold"] == 8
    assert body["peak"] == 10
    assert body["residual_at_close"] == 4
    assert [(a["start"], a["end"], a["level"]) for a in body["alerts"]] == [
        ("2026-11-02T09:15:00Z", "2026-11-02T09:45:00Z", "critical")
    ]

    demographics = client.get(
        f"/api/stores/{test_store.id}/demographics", params={"date_from": DAY, "date_to": DAY}
    )
    assert demographics.status_code == 200
    assert demographics.json()["total"] == 12


def test_occupancy_summary_and_data_range(make_client: Callable, test_store: Store) -> None:
    """Import után az összefoglaló a napra a kézi eredményt adja, a többi nap üres."""
    client: TestClient = make_client(camera_ok)
    base = f"/api/stores/{test_store.id}"
    assert client.get(f"{base}/data-range").json()["first_day"] is None

    client.post("/api/imports", json={"store_id": test_store.id, "date_from": DAY, "date_to": DAY})

    data_range = client.get(f"{base}/data-range").json()
    assert (data_range["first_day"], data_range["last_day"]) == (DAY, DAY)
    assert data_range["data_until"] == "2026-11-02T10:00:00Z"

    summary = client.get(
        f"{base}/occupancy-summary", params={"date_from": "2026-11-01", "date_to": "2026-11-03"}
    )
    assert summary.status_code == 200
    days = summary.json()["days"]
    assert [d["has_data"] for d in days] == [False, True, False]
    assert (days[1]["peak"], days[1]["level"], days[1]["alert_count"]) == (10, "critical", 1)
    assert days[1]["alert_minutes"] == 30

    weekly = client.get(
        f"{base}/traffic",
        params={"date_from": "2026-11-01", "date_to": "2026-11-08", "granularity": "week"},
    ).json()
    assert [b["entries"] for b in weekly["buckets"]] == [12]


def test_capacity_change_changes_alerts(make_client: Callable, test_store: Store) -> None:
    """A kapacitás 20-ra emelése után (küszöb 16) nincs riasztás ugyanarra a napra."""
    client: TestClient = make_client(camera_ok)
    client.post("/api/imports", json={"store_id": test_store.id, "date_from": DAY, "date_to": DAY})

    patched = client.patch(f"/api/stores/{test_store.id}", json={"capacity": 20})
    assert patched.status_code == 200
    assert patched.json()["capacity"] == 20

    body = client.get(f"/api/stores/{test_store.id}/occupancy", params={"date": DAY}).json()
    assert body["warn_threshold"] == 16
    assert body["alerts"] == []


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"opening_time": "13:01:50.327Z"}, id="nem_kerek_idopont"),
        pytest.param({"closing_time": "09:00"}, id="zaras_nyitas_elott"),
        pytest.param({"capacity": 0}, id="nulla_kapacitas"),
        pytest.param({"warn_ratio": 1.5}, id="hibas_arany"),
    ],
)
def test_invalid_store_update_is_rejected(
    make_client: Callable, test_store: Store, changes: dict
) -> None:
    """Hibás boltbeállításra 422, és a bolt változatlan marad."""
    client: TestClient = make_client(camera_ok)

    response = client.patch(f"/api/stores/{test_store.id}", json=changes)

    assert response.status_code == 422
    stores = client.get("/api/stores").json()
    assert (stores[0]["capacity"], stores[0]["opening_time"]) == (10, "10:00:00")


def test_camera_outage_returns_502_and_records_failure(
    make_client: Callable, session_factory: sessionmaker[Session], test_store: Store
) -> None:
    """Elérhetetlen kamerarendszer: 502, nincs mentett sáv, az import 'failed' állapotú."""
    client: TestClient = make_client(camera_down)

    response = client.post(
        "/api/imports", json={"store_id": test_store.id, "date_from": DAY, "date_to": DAY}
    )

    assert response.status_code == 502
    assert count_rows(session_factory, TrafficRecord) == 0
    with session_factory() as session:
        assert session.scalar(select(ImportRun.status)) == "failed"


def test_unknown_store_returns_404(make_client: Callable, test_store: Store) -> None:
    """Nem létező bolt → 404, magyar hibaüzenettel."""
    client: TestClient = make_client(camera_ok)

    response = client.get("/api/stores/99999/occupancy", params={"date": DAY})

    assert response.status_code == 404
    assert "Nincs ilyen bolt" in response.json()["detail"]
