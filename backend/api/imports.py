"""Import-végpontok: új import indítása és a korábbiak listázása."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.api.deps import get_counter_client, get_session
from backend.repositories.traffic import list_import_runs
from backend.schemas.imports import ImportRequest, ImportResult, ImportRunOut
from backend.services.counter_client import CounterClient
from backend.services.import_service import TrafficImportService

router = APIRouter(prefix="/api/imports", tags=["imports"])


@router.post("", response_model=ImportResult, status_code=status.HTTP_201_CREATED)
def create_import(
    request: ImportRequest,
    session: Annotated[Session, Depends(get_session)],
    client: Annotated[CounterClient, Depends(get_counter_client)],
) -> ImportResult:
    """Egy bolt kameraadatainak importja a megadott napokra."""
    outcome = TrafficImportService(session, client).run_import(
        request.store_id, request.date_from, request.date_to
    )
    return ImportResult(**vars(outcome))


@router.get("", response_model=list[ImportRunOut])
def read_imports(
    session: Annotated[Session, Depends(get_session)],
    store_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[ImportRunOut]:
    """A legutóbbi importok, opcionálisan egy boltra szűrve."""
    return [ImportRunOut.model_validate(run) for run in list_import_runs(session, store_id, limit)]
