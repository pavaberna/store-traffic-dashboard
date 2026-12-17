"""Automatikus import: negyedóránként behozza a nyitva tartó boltok mai, lezárult sávjait."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.db.models import Store
from backend.repositories.stores import list_stores
from backend.services.counter_client import CounterClient
from backend.services.errors import CounterUnavailableError
from backend.services.import_service import TrafficImportService

logger = logging.getLogger("footfall.auto_import")

CLOSING_GRACE = timedelta(minutes=30)
STARTUP_DELAY = timedelta(seconds=15)

Clock = Callable[[], datetime]


def is_open_now(store: Store, now: datetime) -> bool:
    """Nyitva van-e a bolt (a zárás utáni fél órában még igen, hogy az utolsó sáv is beérjen)."""
    local = now.astimezone(ZoneInfo(store.timezone))
    opening = datetime.combine(local.date(), store.opening_time, local.tzinfo)
    closing = datetime.combine(local.date(), store.closing_time, local.tzinfo) + CLOSING_GRACE
    return opening <= local <= closing


def import_today(
    session_factory: sessionmaker[Session], client: CounterClient, clock: Clock, only_open: bool
) -> int:
    """A boltok mai napjának importja (egy bolt hibája nem állítja meg a többit); új sávok száma."""
    now = clock()
    inserted = 0
    with session_factory() as session:
        stores = [s for s in list_stores(session) if not only_open or is_open_now(s, now)]
        service = TrafficImportService(session, client, clock)
        for store in stores:
            today = now.astimezone(ZoneInfo(store.timezone)).date()
            try:
                inserted += service.run_import(store.id, today, today).inserted
            except (CounterUnavailableError, SQLAlchemyError) as exc:
                logger.warning(
                    "Automatikus import sikertelen: bolt=%s, hiba=%s",
                    store.code,
                    type(exc).__name__,
                )
    return inserted


class AutoImportScheduler:
    """Háttérütemező: indulás után pótolja a mai napot, utána negyedóránként importál."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        client_factory: Callable[[], CounterClient],
        is_paused: Callable[[], bool],
        clock: Clock = lambda: datetime.now(UTC),
    ) -> None:
        """Az ütemező a megadott adatbázissal és kamerakliens-gyárral dolgozik."""
        self._session_factory = session_factory
        self._client_factory = client_factory
        self._is_paused = is_paused
        self._clock = clock
        self._scheduler = BackgroundScheduler(timezone=UTC)

    def start(self) -> None:
        """Ütemezés indítása: pótlás 15 mp múlva, majd minden negyedóra után 30 mp-cel."""
        self._scheduler.add_job(
            self.run_once,
            DateTrigger(run_date=self._clock() + STARTUP_DELAY),
            kwargs={"only_open": False},
            id="auto-import-catch-up",
        )
        self._scheduler.add_job(
            self.run_once,
            CronTrigger(minute="0,15,30,45", second=30, timezone=UTC),
            kwargs={"only_open": True},
            id="auto-import",
            max_instances=1,
            coalesce=True,
        )
        self._scheduler.start()
        logger.info("Automatikus import bekapcsolva (negyedóránként)")

    def shutdown(self) -> None:
        """Ütemező leállítása a backend leállásakor."""
        self._scheduler.shutdown(wait=False)

    def run_once(self, only_open: bool) -> int:
        """Egy importkör; karbantartás alatt kimarad, mert akkor tilos írni."""
        if self._is_paused():
            logger.info("Karbantartás folyik, az automatikus import kimarad")
            return 0
        client = self._client_factory()
        try:
            inserted = import_today(self._session_factory, client, self._clock, only_open)
        except SQLAlchemyError as exc:
            logger.error(
                "Automatikus import: adatbázishiba (%s), a következő kör újrapróbálja",
                type(exc).__name__,
            )
            return 0
        finally:
            client.close()
        logger.info("Automatikus import kész: %d új sáv", inserted)
        return inserted
