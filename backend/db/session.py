"""Adatbázis-kapcsolat és munkamenet-gyár."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.config import get_settings

DRIVER_PREFIX = "postgresql+psycopg://"


def normalize_url(url: str) -> str:
    """A felhős címek (postgres://, postgresql://) átírása a telepített psycopg 3 meghajtóra."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return DRIVER_PREFIX + url.removeprefix(prefix)
    return url


def make_engine(url: str) -> Engine:
    """Kapcsolat létrehozása a megadott adatbázis-címhez."""
    return create_engine(normalize_url(url), pool_pre_ping=True)


@lru_cache
def get_engine() -> Engine:
    """Az alkalmazás adatbázis-kapcsolata a DATABASE_URL alapján (egyszer jön létre)."""
    url = get_settings().database_url
    if url is None:
        raise RuntimeError("A DATABASE_URL nincs beállítva")
    return make_engine(url.get_secret_value())


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    """Munkamenet-gyár az alkalmazás adatbázisához."""
    return sessionmaker(bind=get_engine(), expire_on_commit=False)
