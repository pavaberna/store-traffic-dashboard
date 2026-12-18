"""Az automatikus import tesztjei: nyitvatartás, mai import, karbantartás alatti kihagyás."""

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.db.models import ImportRun, Store, TrafficRecord
from backend.services.auto_import import AutoImportScheduler, import_today, is_open_now
from backend.services.counter_client import CounterClient
from backend.services.import_service import INTERRUPTED_ERROR, close_interrupted_runs
from tests.test_api_integration import camera_ok


def fixed_clock(hour: int, minute: int) -> datetime:
    """Rögzített UTC időpont 2026-11-02-n (Budapesten UTC+1)."""
    return datetime(2026, 11, 2, hour, minute, tzinfo=UTC)


def camera() -> CounterClient:
    """Kamerakliens rögzített válasszal."""
    return CounterClient("http://counter.test", transport=httpx.MockTransport(camera_ok))


def count(session_factory: sessionmaker[Session], model: type) -> int:
    """Egy tábla sorainak száma."""
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model))


@pytest.mark.parametrize(
    ("utc_hour", "utc_minute", "expected"),
    [
        pytest.param(8, 59, False, id="nyitas_elott"),
        pytest.param(9, 0, True, id="nyitaskor"),
        pytest.param(10, 25, True, id="zaras_utani_fel_oraban"),
        pytest.param(10, 31, False, id="zaras_utan"),
    ],
)
def test_is_open_now(test_store: Store, utc_hour: int, utc_minute: int, expected: bool) -> None:
    """A tesztbolt 10:00–11:00 között van nyitva (helyi idő); zárás után még fél óráig importál."""
    assert is_open_now(test_store, fixed_clock(utc_hour, utc_minute)) is expected


def test_import_today_brings_in_open_stores(
    session_factory: sessionmaker[Session], test_store: Store
) -> None:
    """Nyitvatartás alatt a mai sávok bekerülnek; az ismételt futás nem duplikál."""
    client = camera()

    first = import_today(session_factory, client, lambda: fixed_clock(9, 50), only_open=True)
    second = import_today(session_factory, client, lambda: fixed_clock(10, 5), only_open=True)

    assert (first, second) == (4, 0)
    assert count(session_factory, TrafficRecord) == 4


def test_import_today_skips_closed_stores(
    session_factory: sessionmaker[Session], test_store: Store
) -> None:
    """Zárva tartó boltra nem indul import, importnapló sem keletkezik."""
    inserted = import_today(session_factory, camera(), lambda: fixed_clock(6, 0), only_open=True)

    assert inserted == 0
    assert count(session_factory, ImportRun) == 0


def test_scheduler_pauses_during_maintenance(
    session_factory: sessionmaker[Session], test_store: Store
) -> None:
    """Karbantartás alatt az ütemező nem ír az adatbázisba, és kamerát sem hív."""
    calls: list[str] = []

    def client_factory() -> CounterClient:
        calls.append("hívás")
        return camera()

    scheduler = AutoImportScheduler(
        session_factory, client_factory, is_paused=lambda: True, clock=lambda: fixed_clock(9, 50)
    )

    assert scheduler.run_once(only_open=False) == 0
    assert calls == []
    assert count(session_factory, TrafficRecord) == 0


def test_scheduler_survives_missing_tables() -> None:
    """Üres adatbázisnál (még nincs séma) a kör hibaüzenettel kimarad, az ütemező nem áll le."""
    empty = sessionmaker(bind=create_engine("sqlite://"))
    scheduler = AutoImportScheduler(
        empty, camera, is_paused=lambda: False, clock=lambda: fixed_clock(9, 50)
    )

    assert scheduler.run_once(only_open=True) == 0


def test_interrupted_runs_are_closed_on_startup(
    session_factory: sessionmaker[Session], test_store: Store
) -> None:
    """Az újraindulás előtt bent maradt futó import hibásként záródik, a lezártak nem változnak."""
    started = fixed_clock(9, 0)
    with session_factory() as session, session.begin():
        for status in ("running", "succeeded"):
            session.add(
                ImportRun(
                    store_id=test_store.id,
                    period_from=started,
                    period_to=fixed_clock(10, 0),
                    started_at=started,
                    status=status,
                )
            )

    with session_factory() as session:
        closed = close_interrupted_runs(session, fixed_clock(12, 0))

    with session_factory() as session:
        statuses = sorted(session.scalars(select(ImportRun.status)).all())
        failed = session.scalars(select(ImportRun).where(ImportRun.status == "failed")).one()
    assert closed == 1
    assert statuses == ["failed", "succeeded"]
    assert failed.error == INTERRUPTED_ERROR
