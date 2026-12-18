"""Tartalmi ellenőrzés ujjlenyomattal: sorok, kapcsolatok, szabályeredmény, azonosítóképzés."""

import logging
from collections.abc import Mapping
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from backend.db.session import make_engine
from backend.domain.fingerprint import compare_fingerprints
from backend.services.fingerprint_service import database_fingerprint

logger = logging.getLogger("footfall.maintenance.verify")


class VerificationError(RuntimeError):
    """A visszaállított adatbázis tartalma eltér a várttól."""


def direct_fingerprint(url: str, reference_date: date) -> dict[str, Any]:
    """Ujjlenyomat közvetlen adatbázis-kapcsolaton (helyi próba vagy új példány)."""
    engine = make_engine(url)
    try:
        with Session(engine) as session:
            return database_fingerprint(session, reference_date)
    finally:
        engine.dispose()


def summary(fingerprint: Mapping) -> str:
    """Rövid, titok nélküli összegzés a naplóba (táblánkénti sorszám)."""
    tables = fingerprint.get("tables", {})
    return ", ".join(f"{name}={info['count']}" for name, info in tables.items())


def ensure_match(expected: Mapping, actual: Mapping, label: str) -> None:
    """Hibát dob, ha a két ujjlenyomat eltér, vagy a várt adatbázis üres."""
    if not any(info["count"] for info in expected.get("tables", {}).values()):
        raise VerificationError(f"{label}: a várt ujjlenyomat üres adatbázisé, nem folytatjuk")
    problems = compare_fingerprints(expected, actual)
    if problems:
        raise VerificationError(f"{label}: eltérés -> " + "; ".join(problems))
    logger.info("%s: egyezik (%s)", label, summary(actual))
