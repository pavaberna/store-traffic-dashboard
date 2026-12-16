"""Az adatbázis ujjlenyomatának kiszámítása (a mentés-visszaállítás ellenőrzéséhez)."""

from datetime import date
from typing import Any

from sqlalchemy import Table, func, select, text
from sqlalchemy.orm import Session

from backend.db.base import Base
from backend.db.models import Store
from backend.domain.fingerprint import report_digest, rows_digest
from backend.services.query_service import TrafficQueryService

ORPHAN_QUERIES = {
    "device→store": "SELECT count(*) FROM device d LEFT JOIN store s ON s.id = d.store_id "
    "WHERE s.id IS NULL",
    "traffic_record→device": "SELECT count(*) FROM traffic_record r "
    "LEFT JOIN device d ON d.id = r.device_id WHERE d.id IS NULL",
    "traffic_record→import_run": "SELECT count(*) FROM traffic_record r "
    "LEFT JOIN import_run i ON i.id = r.import_run_id "
    "WHERE r.import_run_id IS NOT NULL AND i.id IS NULL",
    "traffic_demographic→traffic_record": "SELECT count(*) FROM traffic_demographic t "
    "LEFT JOIN traffic_record r ON r.id = t.traffic_record_id WHERE r.id IS NULL",
}


def _table_info(session: Session, table: Table) -> dict[str, Any]:
    rows = session.execute(select(table).order_by(*table.primary_key.columns)).all()
    return {"count": len(rows), "sha256": rows_digest(rows)}


def _sequence_ok(session: Session, table: Table) -> bool:
    sequence = session.scalar(text("SELECT pg_get_serial_sequence(:t, 'id')"), {"t": table.name})
    if sequence is None:
        return True
    last_value, is_called = session.execute(
        text(f"SELECT last_value, is_called FROM {sequence}")
    ).one()
    next_value = last_value + 1 if is_called else last_value
    max_id = session.scalar(select(func.max(table.c.id))) or 0
    return next_value > max_id


def database_fingerprint(session: Session, reference_date: date) -> dict[str, Any]:
    """Táblánkénti sorszám és tartalom-hash, árva rekordok, azonosítóképzés, szabályeredmény."""
    tables = Base.metadata.sorted_tables
    stores = session.scalars(select(Store).order_by(Store.code)).all()
    queries = TrafficQueryService(session)
    return {
        "reference_date": reference_date.isoformat(),
        "tables": {table.name: _table_info(session, table) for table in tables},
        "orphans": {name: session.scalar(text(sql)) for name, sql in ORPHAN_QUERIES.items()},
        "sequences_ok": {table.name: _sequence_ok(session, table) for table in tables},
        "rule": {
            store.code: report_digest(queries.occupancy(store.id, reference_date).report)
            for store in stores
        },
    }
