"""Tartós JSON-állapot és zár: egyszerre egy futás, megszakítás után folytatható."""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


class LockError(RuntimeError):
    """Már fut egy másik karbantartás (vagy egy korábbi futás zárja bent maradt)."""


@dataclass
class RunState:
    """Egy csere futásának lépésenként rögzített állapota (titok nélkül)."""

    run_id: str
    reason: str
    started_at: str
    old_postgres_id: str
    reference_date: str
    mode: str = "replace"
    planned_key: str | None = None
    status: str = "running"
    completed_steps: list[str] = field(default_factory=list)
    owner_id: str | None = None
    ip_allow_list: list[dict[str, str]] = field(default_factory=list)
    new_postgres_name: str | None = None
    new_postgres_id: str | None = None
    backup_path: str | None = None
    backup_sha256: str | None = None
    expected_fingerprint: dict[str, Any] | None = None
    deploy_id: str | None = None
    error: str | None = None
    finished_at: str | None = None


@dataclass
class ControllerState:
    """A vezérlő teljes állapota: aktív adatbázis, aktuális futás, előzmények."""

    active_postgres_id: str | None = None
    completed_planned: list[str] = field(default_factory=list)
    run: RunState | None = None
    history: list[dict[str, Any]] = field(default_factory=list)


def load_state(path: Path) -> ControllerState:
    """Az állapot beolvasása; ha még nincs fájl, üres állapot."""
    if not path.exists():
        return ControllerState()
    raw = json.loads(path.read_text(encoding="utf-8"))
    run = raw.get("run")
    return ControllerState(
        active_postgres_id=raw.get("active_postgres_id"),
        completed_planned=list(raw.get("completed_planned", [])),
        run=RunState(**run) if run else None,
        history=list(raw.get("history", [])),
    )


def save_state(path: Path, state: ControllerState) -> None:
    """Atomikus mentés: ideiglenes fájlba ír, majd egy lépésben lecseréli."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class RunLock:
    """Kizárólagos zárfájl; a második példány LockError-t kap."""

    def __init__(self, path: Path) -> None:
        """A zárfájl útvonala."""
        self._path = path

    def __enter__(self) -> RunLock:
        """A zár megszerzése."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise LockError(
                f"Már fut egy karbantartás (zárfájl: {self._path}). Ha biztosan nem fut, "
                "töröld a zárfájlt, majd indítsd újra."
            ) from exc
        with os.fdopen(fd, "w") as handle:
            handle.write(str(os.getpid()))
        return self

    def __exit__(self, *exc_info: object) -> None:
        """A zár elengedése."""
        self._path.unlink(missing_ok=True)
