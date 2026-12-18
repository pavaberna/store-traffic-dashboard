"""A FastAPI-alkalmazás belépési pontja."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from backend.api.imports import router as imports_router
from backend.api.internal import router as internal_router
from backend.api.maintenance_guard import MaintenanceGuard
from backend.api.stores import router as stores_router
from backend.api.traffic import router as traffic_router
from backend.config import get_settings
from backend.db.session import get_sessionmaker
from backend.logging_config import setup_logging
from backend.services.auto_import import AutoImportScheduler
from backend.services.counter_client import CounterClient
from backend.services.errors import CounterUnavailableError, NotFoundError
from backend.services.import_service import close_interrupted_runs
from backend.simulator.router import router as simulator_router

logger = logging.getLogger("footfall.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Induláskor naplózás beállítása és (ha be van kapcsolva) az automatikus import indítása."""
    settings = get_settings()
    setup_logging(settings.log_level)
    logger.info("A backend elindul, verzió: %s", settings.app_version)
    scheduler = _start_auto_import()
    yield
    if scheduler is not None:
        scheduler.shutdown()
    logger.info("A backend leáll")


def _close_interrupted_runs() -> None:
    try:
        with get_sessionmaker()() as session:
            closed = close_interrupted_runs(session, datetime.now(UTC))
    except SQLAlchemyError:
        logger.exception("A megszakadt importok lezárása nem sikerült")
        return
    if closed:
        logger.warning("Megszakadt importok lezárva hibásként: %d", closed)


def _start_auto_import() -> AutoImportScheduler | None:
    settings = get_settings()
    if not settings.auto_import_enabled:
        return None
    base_url = settings.simulator_base_url
    if not base_url:
        logger.warning("Az automatikus importhoz a SIMULATOR_BASE_URL beállítása szükséges")
        return None
    _close_interrupted_runs()
    scheduler = AutoImportScheduler(
        session_factory=get_sessionmaker(),
        client_factory=lambda: CounterClient(base_url),
        is_paused=lambda: get_settings().maintenance_mode,
    )
    scheduler.start()
    return scheduler


app = FastAPI(title="FootfallWatch API", version=get_settings().app_version, lifespan=lifespan)

maintenance_guard = MaintenanceGuard(is_enabled=lambda: get_settings().maintenance_mode)
app.state.maintenance_guard = maintenance_guard
app.middleware("http")(maintenance_guard)

app.include_router(internal_router)
app.include_router(stores_router)
app.include_router(imports_router)
app.include_router(traffic_router)
app.include_router(simulator_router)


@app.exception_handler(NotFoundError)
async def handle_not_found(request: Request, exc: NotFoundError) -> JSONResponse:
    """Nem létező erőforrás → 404."""
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def handle_value_error(request: Request, exc: ValueError) -> JSONResponse:
    """Szabályt sértő bemenet → 422."""
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(CounterUnavailableError)
async def handle_counter_unavailable(
    request: Request, exc: CounterUnavailableError
) -> JSONResponse:
    """A kamerarendszer nem érhető el → 502."""
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(SQLAlchemyError)
async def handle_database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Adatbázishiba → 500, belső részletek nélkül."""
    logger.error("Adatbázishiba: %s %s – %s", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "Adatbázishiba történt"})


class HealthOut(BaseModel):
    """Az állapotellenőrzés válasza."""

    status: str
    version: str
    maintenance_mode: bool


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """A főcím az API-leírásra visz (a backendnek nincs saját kezdőlapja)."""
    return RedirectResponse("/docs")


@app.get("/health", response_model=HealthOut, tags=["health"])
def health() -> HealthOut:
    """Jelzi, hogy a backend él-e, és karbantartási módban van-e (az adatbázishoz nem nyúl)."""
    settings = get_settings()
    return HealthOut(
        status="ok", version=settings.app_version, maintenance_mode=settings.maintenance_mode
    )
