"""Belső karbantartási végpontok, csak X-Maintenance-Token fejléccel érhetők el."""

import logging
import secrets
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.api.deps import get_session
from backend.config import get_settings
from backend.db.models import ImportRun, MaintenanceProbe
from backend.services.fingerprint_service import database_fingerprint

logger = logging.getLogger("footfall.api.internal")


def require_token(
    x_maintenance_token: Annotated[str | None, Header()] = None,
) -> None:
    """Hiányzó vagy hibás token esetén 401; a token összevetése időzítésbiztos."""
    expected = get_settings().maintenance_token
    if (
        expected is None
        or x_maintenance_token is None
        or not secrets.compare_digest(x_maintenance_token, expected.get_secret_value())
    ):
        logger.warning("Elutasított belső hívás: hiányzó vagy hibás token")
        raise HTTPException(status_code=401, detail="Hiányzó vagy érvénytelen karbantartási token")


router = APIRouter(
    prefix="/internal/maintenance", tags=["internal"], dependencies=[Depends(require_token)]
)

SessionDep = Annotated[Session, Depends(get_session)]


class StatusOut(BaseModel):
    """A backend állapota a karbantartó vezérlő számára."""

    maintenance_mode: bool
    in_flight_writes: int
    running_imports: int
    db_ok: bool
    app_version: str


class ProbeIn(BaseModel):
    """A próbaírás kérése."""

    run_id: str = Field(min_length=1, max_length=64)


class ProbeOut(BaseModel):
    """A visszaolvasott próbaírás."""

    run_id: str
    written_at: datetime


@router.get("/status", response_model=StatusOut)
def maintenance_status(request: Request, session: SessionDep) -> StatusOut:
    """Karbantartási mód, futó írások és importok, adatbázis-elérhetőség."""
    settings = get_settings()
    try:
        session.execute(text("SELECT 1"))
        running = session.scalar(
            select(func.count()).select_from(ImportRun).where(ImportRun.status == "running")
        )
        db_ok = True
    except SQLAlchemyError:
        running, db_ok = 0, False
    return StatusOut(
        maintenance_mode=settings.maintenance_mode,
        in_flight_writes=request.app.state.maintenance_guard.in_flight_writes,
        running_imports=running or 0,
        db_ok=db_ok,
        app_version=settings.app_version,
    )


@router.get("/fingerprint")
def maintenance_fingerprint(reference_date: date, session: SessionDep) -> dict[str, Any]:
    """Az adatbázis ujjlenyomata a visszaállítás utóellenőrzéséhez."""
    return database_fingerprint(session, reference_date)


@router.post("/probe", response_model=ProbeOut, status_code=status.HTTP_201_CREATED)
def maintenance_probe(probe: ProbeIn, session: SessionDep) -> ProbeOut:
    """Próbasor írása és visszaolvasása; karbantartási módban is működik."""
    existing = session.scalar(
        select(MaintenanceProbe).where(MaintenanceProbe.run_id == probe.run_id)
    )
    if existing is None:
        session.add(MaintenanceProbe(run_id=probe.run_id, written_at=datetime.now(UTC)))
        session.commit()
    stored = session.scalar(select(MaintenanceProbe).where(MaintenanceProbe.run_id == probe.run_id))
    if stored is None:
        raise HTTPException(status_code=500, detail="A próbaírás visszaolvasása nem sikerült")
    logger.info("Próbaírás rendben: %s", probe.run_id)
    return ProbeOut(run_id=stored.run_id, written_at=stored.written_at)
