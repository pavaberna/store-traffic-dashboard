"""Séma létrehozása és demóboltok betöltése: python -m backend.db.init_db [--seed]."""

import argparse
import logging
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db.base import Base
from backend.db.models import Device, Store
from backend.db.session import get_engine
from backend.logging_config import setup_logging
from backend.simulator.catalog import STORES

logger = logging.getLogger("footfall.db")


def create_schema(engine: Engine) -> None:
    """Létrehozza a hiányzó táblákat; a meglévőkhöz nem nyúl."""
    Base.metadata.create_all(engine)


def seed_stores(session: Session) -> int:
    """Betölti a demóboltokat és eszközeiket; a már meglévő boltokat kihagyja."""
    existing = set(session.scalars(select(Store.code)))
    new_stores = [
        Store(
            code=spec.code,
            name=spec.name,
            timezone=spec.timezone,
            capacity=spec.capacity,
            warn_ratio=Decimal(str(spec.warn_ratio)),
            opening_time=spec.opening,
            closing_time=spec.closing,
            devices=[Device(code=d.code, label=d.label) for d in spec.devices],
        )
        for spec in STORES
        if spec.code not in existing
    ]
    session.add_all(new_stores)
    return len(new_stores)


def main() -> None:
    """Parancssori belépési pont."""
    parser = argparse.ArgumentParser(description="FootfallWatch adatbázis inicializálása")
    parser.add_argument("--seed", action="store_true", help="demóboltok betöltése")
    args = parser.parse_args()

    setup_logging(get_settings().log_level)
    engine = get_engine()
    create_schema(engine)
    logger.info("A séma kész")

    if args.seed:
        with Session(engine) as session, session.begin():
            added = seed_stores(session)
        logger.info("Betöltött új boltok száma: %d", added)


if __name__ == "__main__":
    main()
