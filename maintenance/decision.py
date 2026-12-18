"""A cseredöntés tiszta függvényekkel: mikor kell és szabad adatbázist cserélni."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Decision:
    """A döntés: kell-e csere, és miért."""

    replace: bool
    reason: str


def parse_utc(value: str | None) -> datetime | None:
    """ISO időpont értelmezése; időzóna nélküli vagy hibás érték esetén None."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def planned_key(planned_at: datetime | None) -> str | None:
    """A tervezett időpont azonosítója a teljesített kérések nyilvántartásához."""
    return planned_at.isoformat() if planned_at is not None else None


def replacement_reason(
    database: Mapping | None,
    now: datetime,
    planned_at: datetime | None,
    warning_days: int,
    completed: Collection[str],
) -> str | None:
    """A csere oka (tervezett időpont vagy közeli lejárat), vagy None, ha nincs ok."""
    if not database or not database.get("id"):
        return None
    key = planned_key(planned_at)
    if planned_at is not None and now >= planned_at and key not in completed:
        return f"tervezett karbantartás ({key})"
    expires_at = parse_utc(database.get("expiresAt"))
    if expires_at is not None and expires_at - now <= timedelta(days=warning_days):
        return f"hamarosan lejár ({expires_at.isoformat()})"
    return None


def decide(
    database: Mapping | None,
    now: datetime,
    planned_at: datetime | None,
    warning_days: int,
    completed: Collection[str],
    approved_id: str | None,
) -> Decision:
    """Teljes döntés: ok, szolgáltatói állapot és előzetes jóváhagyás együtt."""
    if now.tzinfo is None or (planned_at is not None and planned_at.tzinfo is None):
        return Decision(False, "időzóna nélküli időpont, nem dönthető el biztonságosan")
    if not database:
        return Decision(False, "nincs adat a szolgáltatótól, nem cserélünk")
    reason = replacement_reason(database, now, planned_at, warning_days, completed)
    if reason is None:
        return Decision(False, "nincs ok a cserére")
    if database.get("status") != "available":
        return Decision(False, f"{reason}, de az adatbázis állapota: {database.get('status')}")
    if approved_id != database.get("id"):
        return Decision(False, f"{reason}, de nincs előzetes jóváhagyás erre az azonosítóra")
    return Decision(True, reason)
