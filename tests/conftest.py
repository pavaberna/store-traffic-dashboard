"""Közös tesztkörnyezet: külön tesztadatbázis és helyettesített kamerarendszer."""

from collections.abc import Callable, Iterator
from datetime import time
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.api.deps import get_counter_client, get_session
from backend.config import get_settings
from backend.db.base import Base
from backend.db.models import Device, Store
from backend.db.session import make_engine
from backend.main import app
from backend.services.counter_client import CounterClient

Handler = Callable[[httpx.Request], httpx.Response]


class _TestSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    test_database_url: str | None = None
    database_url: str | None = None


@pytest.fixture(scope="session", autouse=True)
def no_auto_import() -> None:
    """A tesztek alatt soha nem indul háttérimport, akkor sem, ha a .env bekapcsolja."""
    get_settings().auto_import_enabled = False


@pytest.fixture(scope="session")
def test_engine() -> Iterator[Engine]:
    """A tesztadatbázis kapcsolata; a séma a tesztfutás elején jön létre, a végén törlődik."""
    settings = _TestSettings()
    if not settings.test_database_url:
        pytest.fail("A TEST_DATABASE_URL nincs beállítva, az adatbázisos tesztek nem futhatnak")
    if settings.test_database_url == settings.database_url:
        pytest.exit("A TEST_DATABASE_URL nem egyezhet a DATABASE_URL-lel!", returncode=1)

    engine = make_engine(settings.test_database_url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def session_factory(test_engine: Engine) -> sessionmaker[Session]:
    """Minden teszt üres táblákkal indul."""
    with test_engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    return sessionmaker(bind=test_engine, expire_on_commit=False)


@pytest.fixture
def test_store(session_factory: sessionmaker[Session]) -> Store:
    """Egy tesztbolt: kapacitás 10, arány 0.8, nyitva 10:00–11:00 (Budapest), egy kamera."""
    with session_factory() as session, session.begin():
        store = Store(
            code="TEST",
            name="Tesztbolt",
            timezone="Europe/Budapest",
            capacity=10,
            warn_ratio=Decimal("0.8"),
            opening_time=time(10),
            closing_time=time(11),
            devices=[Device(code="TEST-E1", label="Főbejárat")],
        )
        session.add(store)
    return store


@pytest.fixture
def make_client(
    session_factory: sessionmaker[Session],
) -> Iterator[Callable[[Handler], TestClient]]:
    """TestClient gyár: a valódi API és adatbázis-kód fut, csak a kamerarendszer helyettesített."""

    def override_session() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    clients: list[TestClient] = []

    def build(handler: Handler) -> TestClient:
        def override_counter() -> Iterator[CounterClient]:
            client = CounterClient(
                "http://counter.test", transport=httpx.MockTransport(handler), sleep=lambda _: None
            )
            yield client
            client.close()

        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[get_counter_client] = override_counter
        test_client = TestClient(app)
        test_client.__enter__()
        clients.append(test_client)
        return test_client

    yield build
    for test_client in clients:
        test_client.__exit__(None, None, None)
    app.dependency_overrides.clear()
