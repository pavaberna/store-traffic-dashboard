"""A FastAPI-alkalmazás belépési pontja."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel

from backend.config import get_settings
from backend.logging_config import setup_logging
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
app.include_router(simulator_router)


class HealthOut(BaseModel):
    """Az állapotellenőrzés válasza."""

    status: str
    version: str


@app.get("/health", response_model=HealthOut, tags=["health"])
def health() -> HealthOut:
    """Jelzi, hogy a backend folyamat él-e (az adatbázishoz nem nyúl)."""
    return HealthOut(status="ok", version=get_settings().app_version)
