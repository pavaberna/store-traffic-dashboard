"""Bolt-végpontok: listázás és beállítások módosítása."""

import logging
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.api.deps import get_session
from backend.repositories.stores import get_store, list_stores
from backend.schemas.store import StoreOut, StoreUpdate

logger = logging.getLogger("footfall.api")

router = APIRouter(prefix="/api/stores", tags=["stores"])

SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[StoreOut])
def read_stores(session: SessionDep) -> list[StoreOut]:
    """Az összes bolt a kameráival."""
    return [StoreOut.model_validate(store) for store in list_stores(session)]


@router.patch("/{store_id}", response_model=StoreOut)
def update_store(store_id: int, changes: StoreUpdate, session: SessionDep) -> StoreOut:
    """A kapacitás, a figyelmeztetési arány vagy a nyitvatartás módosítása."""
    store = get_store(session, store_id)
    data = changes.model_dump(exclude_unset=True)
    opening = data.get("opening_time", store.opening_time)
    closing = data.get("closing_time", store.closing_time)
    if closing <= opening:
        raise ValueError("A zárási időnek későbbinek kell lennie a nyitásnál")

    if "warn_ratio" in data:
        data["warn_ratio"] = Decimal(str(data["warn_ratio"]))
    for field, value in data.items():
        setattr(store, field, value)
    session.commit()
    logger.info("Bolt módosítva: %s, mezők: %s", store.code, ", ".join(data))
    return StoreOut.model_validate(store)
