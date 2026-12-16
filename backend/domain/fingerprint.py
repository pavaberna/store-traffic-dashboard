"""Az adatbázis-tartalom ujjlenyomata: kanonikus alak és összehasonlítás (tiszta függvények)."""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, time
from decimal import Decimal
from hashlib import sha256

from backend.domain.occupancy import OccupancyReport


def canonical_value(value: object) -> object:
    """Egy mezőérték szöveges, időzónától független alakja."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date | time):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def rows_digest(rows: Iterable[Sequence[object]]) -> str:
    """A sorok SHA-256 lenyomata kanonikus JSON-alakban (a sorrend számít)."""
    canonical = [[canonical_value(v) for v in row] for row in rows]
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()


def report_digest(report: OccupancyReport) -> str:
    """A telítettségi szabály eredményének lenyomata."""
    payload = json.dumps(asdict(report), default=canonical_value, separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()


def compare_fingerprints(expected: Mapping, actual: Mapping) -> list[str]:
    """A két ujjlenyomat eltérései emberi nyelven; üres lista, ha minden egyezik."""
    problems: list[str] = []
    for table, info in expected.get("tables", {}).items():
        other = actual.get("tables", {}).get(table)
        if other is None:
            problems.append(f"Hiányzó tábla: {table}")
        elif other["count"] != info["count"]:
            problems.append(f"Eltérő sorszám ({table}): {info['count']} ≠ {other['count']}")
        elif other["sha256"] != info["sha256"]:
            problems.append(f"Eltérő tartalom ({table})")
    for relation, count in actual.get("orphans", {}).items():
        if count:
            problems.append(f"Árva rekordok ({relation}): {count}")
    for table, ok in actual.get("sequences_ok", {}).items():
        if not ok:
            problems.append(f"Az azonosítóképzés ütközne ({table})")
    for store, digest in expected.get("rule", {}).items():
        if actual.get("rule", {}).get(store) != digest:
            problems.append(f"Eltérő szabályeredmény ({store})")
    return problems
