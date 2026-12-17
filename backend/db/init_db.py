"""Séma, demóboltok és korábbi napok: python -m backend.db.init_db [--seed] [--since NAP]."""

import argparse
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db.base import Base
from backend.db.models import Device, Store
from backend.db.session import get_engine
from backend.logging_config import setup_logging
from backend.repositories.traffic import upsert_readings
from backend.simulator.catalog import STORES
from backend.simulator.generator import generate_day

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


def seed_history(
    session: Session, first_day: date, last_day: date, seed: int, anomaly_rate: float
) -> int:
    """A [first_day, last_day] napok szimulált adatainak betöltése a generátor hívásával."""
    devices = {d.code: d.id for d in session.scalars(select(Device))}
    now = datetime.now(UTC)
    days = [first_day + timedelta(days=i) for i in range((last_day - first_day).days + 1)]
    inserted = 0
    for store in STORES:
        for device in store.devices:
            if device.code not in devices:
                continue
            for day in days:
                readings = generate_day(store, device, day, seed, anomaly_rate)
                counts = upsert_readings(session, devices[device.code], readings, None, now)
                inserted += counts.inserted
    return inserted


def main() -> None:
    """Parancssori belépési pont."""
    parser = argparse.ArgumentParser(description="FootfallWatch adatbázis inicializálása")
    parser.add_argument("--seed", action="store_true", help="demóboltok betöltése")
    history = parser.add_mutually_exclusive_group()
    history.add_argument("--days", type=int, default=0, help="ennyi korábbi nap betöltése")
    history.add_argument(
        "--since", type=date.fromisoformat, help="adatok ettől a naptól (ÉÉÉÉ-HH-NN) tegnapig"
    )
    args = parser.parse_args()

    settings = get_settings()
    setup_logging(settings.log_level)
    engine = get_engine()
    create_schema(engine)
    logger.info("A séma kész")

    if args.seed:
        with Session(engine) as session, session.begin():
            added = seed_stores(session)
        logger.info("Betöltött új boltok száma: %d", added)

    last_day = date.today() - timedelta(days=1)
    first_day = args.since or (date.today() - timedelta(days=args.days) if args.days else None)
    if first_day is not None and first_day <= last_day:
        logger.info("Korábbi adatok betöltése: %s – %s", first_day, last_day)
        with Session(engine) as session, session.begin():
            inserted = seed_history(
                session, first_day, last_day, settings.sim_seed, settings.sim_anomaly_rate
            )
        logger.info("Betöltött új sávok száma: %d", inserted)


if __name__ == "__main__":
    main()
