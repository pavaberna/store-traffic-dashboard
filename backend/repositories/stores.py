"""Boltok lekérdezése."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.db.models import Store
from backend.services.errors import NotFoundError


def list_stores(session: Session) -> list[Store]:
    """Az összes bolt az eszközeivel, kód szerint rendezve."""
    query = select(Store).options(selectinload(Store.devices)).order_by(Store.code)
    return list(session.scalars(query))


def get_store(session: Session, store_id: int) -> Store:
    """Egy bolt az eszközeivel; ha nincs ilyen, NotFoundError."""
    store = session.scalar(
        select(Store).options(selectinload(Store.devices)).where(Store.id == store_id)
    )
    if store is None:
        raise NotFoundError(f"Nincs ilyen bolt: {store_id}")
    return store
