"""A FastAPI-alkalmazás belépési pontja."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from backend.api.imports import router as imports_router
from backend.api.internal import router as internal_router
from backend.api.maintenance_guard import MaintenanceGuard
from backend.api.stores import router as stores_router
from backend.api.traffic import router as traffic_router
from backend.config import get_settings
from backend.logging_config import setup_logging
from backend.services.errors import CounterUnavailableError, NotFoundError
from backend.simulator.router import router as simulator_router

logger = logging.getLogger("footfall.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Induláskor beállítja a naplózást, és naplózza az indulást és a leállást."""
    settings = get_settings()
    setup_logging(settings.log_level)
    logger.info("A backend elindul, verzió: %s", settings.app_version)
    yield
    logger.info("A backend leáll")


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


@app.get("/health", response_model=HealthOut, tags=["health"])
def health() -> HealthOut:
    """Jelzi, hogy a backend folyamat él-e (az adatbázishoz nem nyúl)."""
    return HealthOut(status="ok", version=get_settings().app_version)
