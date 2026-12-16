"""A végpontok közös függőségei (FastAPI dependency-k)."""

from collections.abc import Iterator

from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db.session import get_sessionmaker
from backend.services.counter_client import CounterClient


def get_session() -> Iterator[Session]:
    """Kérésenként egy adatbázis-munkamenet, amely a kérés végén lezárul."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


def get_counter_client() -> Iterator[CounterClient]:
    """Kamerakliens a SIMULATOR_BASE_URL címre."""
    base_url = get_settings().simulator_base_url
    if not base_url:
        raise RuntimeError("A SIMULATOR_BASE_URL nincs beállítva")
    client = CounterClient(base_url)
    try:
        yield client
    finally:
        client.close()
