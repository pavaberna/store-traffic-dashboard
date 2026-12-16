"""Karbantartási mód és a token-védett belső végpontok."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.config import get_settings
from backend.db.models import MaintenanceProbe, Store
from backend.domain.fingerprint import compare_fingerprints
from tests.test_api_integration import DAY, camera_ok

TOKEN = "teszt-token"


@pytest.fixture(autouse=True)
def maintenance_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Minden tesztben ismert karbantartási token, kikapcsolt karbantartási móddal."""
    monkeypatch.setattr(get_settings(), "maintenance_token", SecretStr(TOKEN))
    monkeypatch.setattr(get_settings(), "maintenance_mode", False)


def test_writes_are_blocked_in_maintenance_mode(
    make_client: Callable, test_store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Karbantartásban az írás 503 + Retry-After, az olvasás működik."""
    client: TestClient = make_client(camera_ok)
    monkeypatch.setattr(get_settings(), "maintenance_mode", True)

    imported = client.post(
        "/api/imports", json={"store_id": test_store.id, "date_from": DAY, "date_to": DAY}
    )
    patched = client.patch(f"/api/stores/{test_store.id}", json={"capacity": 20})
    listed = client.get("/api/stores")

    assert imported.status_code == 503
    assert "Retry-After" in imported.headers
    assert patched.status_code == 503
    assert listed.status_code == 200
    assert listed.json()[0]["capacity"] == 10


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="nincs_token"),
        pytest.param({"X-Maintenance-Token": "rossz"}, id="rossz_token"),
    ],
)
def test_internal_endpoints_require_token(
    make_client: Callable, test_store: Store, headers: dict
) -> None:
    """Token nélkül vagy hibás tokennel 401."""
    client: TestClient = make_client(camera_ok)

    assert client.get("/internal/maintenance/status", headers=headers).status_code == 401
    assert (
        client.post(
            "/internal/maintenance/probe", json={"run_id": "x"}, headers=headers
        ).status_code
        == 401
    )


def test_status_reports_maintenance_state(
    make_client: Callable, test_store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A státusz mutatja a karbantartási módot és az adatbázis elérhetőségét."""
    client: TestClient = make_client(camera_ok)
    monkeypatch.setattr(get_settings(), "maintenance_mode", True)

    body = client.get("/internal/maintenance/status", headers={"X-Maintenance-Token": TOKEN}).json()

    assert body["maintenance_mode"] is True
    assert body["in_flight_writes"] == 0
    assert body["running_imports"] == 0
    assert body["db_ok"] is True


def test_probe_write_works_during_maintenance(
    make_client: Callable,
    session_factory: sessionmaker[Session],
    test_store: Store,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A próbaírás karbantartási módban is működik, és bekerül az adatbázisba."""
    client: TestClient = make_client(camera_ok)
    monkeypatch.setattr(get_settings(), "maintenance_mode", True)

    response = client.post(
        "/internal/maintenance/probe",
        json={"run_id": "proba-1"},
        headers={"X-Maintenance-Token": TOKEN},
    )

    assert response.status_code == 201
    with session_factory() as session:
        assert session.scalar(select(MaintenanceProbe.run_id)) == "proba-1"


def test_fingerprint_detects_changes(make_client: Callable, test_store: Store) -> None:
    """Az ujjlenyomat stabil, és egy új import után eltér a korábbitól."""
    client: TestClient = make_client(camera_ok)
    headers = {"X-Maintenance-Token": TOKEN}
    params = {"reference_date": DAY}

    before = client.get("/internal/maintenance/fingerprint", params=params, headers=headers).json()
    again = client.get("/internal/maintenance/fingerprint", params=params, headers=headers).json()
    client.post("/api/imports", json={"store_id": test_store.id, "date_from": DAY, "date_to": DAY})
    after = client.get("/internal/maintenance/fingerprint", params=params, headers=headers).json()

    assert compare_fingerprints(before, again) == []
    assert after["tables"]["traffic_record"]["count"] == 4
    assert all(count == 0 for count in after["orphans"].values())
    assert all(after["sequences_ok"].values())
    problems = compare_fingerprints(before, after)
    assert any("traffic_record" in p for p in problems)
    assert any("szabályeredmény" in p for p in problems)
