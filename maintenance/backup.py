"""Újrafelhasználható mentés (pg_dump) és visszaállítás (pg_restore), titok nélküli naplózással."""

import hashlib
import json
import logging
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from backend.db.session import normalize_url

logger = logging.getLogger("footfall.maintenance.backup")

Runner = Callable[..., subprocess.CompletedProcess]
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class BackupError(RuntimeError):
    """A mentés vagy a visszaállítás nem sikerült, vagy a mentésfájl hibás."""


@dataclass(frozen=True)
class BackupInfo:
    """Egy mentés adatai (kapcsolódási adat nélkül)."""

    path: str
    sha256: str
    size: int
    source_id: str
    created_at: str


def libpq_env(url: str) -> dict[str, str]:
    """Kapcsolódási URL-ből libpq környezeti változók; a jelszó így nem kerül parancssorba."""
    parsed = make_url(normalize_url(url))
    env = {
        "PGHOST": parsed.host or "localhost",
        "PGPORT": str(parsed.port or 5432),
        "PGUSER": parsed.username or "",
        "PGPASSWORD": parsed.password or "",
        "PGDATABASE": parsed.database or "",
    }
    sslmode = parsed.query.get("sslmode")
    if isinstance(sslmode, str):
        env["PGSSLMODE"] = sslmode
    elif env["PGHOST"] not in LOCAL_HOSTS:
        env["PGSSLMODE"] = "require"
    return env


def require_tools() -> None:
    """A pg_dump és a pg_restore elérhetősége a PATH-on."""
    missing = [tool for tool in ("pg_dump", "pg_restore") if shutil.which(tool) is None]
    if missing:
        raise BackupError(f"Nem található a PATH-on: {', '.join(missing)}")


def file_sha256(path: Path) -> str:
    """A fájl SHA-256 lenyomata."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(runner: Runner, args: list[str], url: str, action: str) -> None:
    env = {**os.environ, **libpq_env(url)}
    result = runner(args, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        last_line = (result.stderr or "").strip().splitlines()[-1:] or ["ismeretlen hiba"]
        raise BackupError(f"{action} sikertelen: {last_line[0][:300]}")


def create_backup(
    url: str, source_id: str, backup_dir: Path, runner: Runner = subprocess.run
) -> BackupInfo:
    """Egyedi formátumú mentés időbélyeggel és forrásazonosítóval, mellé metaadat-fájl."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(UTC)
    path = backup_dir / f"{created_at:%Y%m%dT%H%M%SZ}_{source_id}.dump"
    logger.info("Mentés indul: %s -> %s", source_id, path.name)
    _run(
        runner,
        ["pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(path)],
        url,
        "A mentés (pg_dump)",
    )
    info = BackupInfo(
        path=str(path),
        sha256=file_sha256(path),
        size=path.stat().st_size,
        source_id=source_id,
        created_at=created_at.isoformat(),
    )
    path.with_suffix(".json").write_text(json.dumps(asdict(info), indent=2), encoding="utf-8")
    logger.info("Mentés kész: %s (%d bájt)", path.name, info.size)
    return info


def validate_backup(
    path: Path, expected_sha256: str | None, runner: Runner = subprocess.run
) -> None:
    """A mentésfájl létezik, nem üres, a lenyomata egyezik, és a pg_restore olvasni tudja."""
    if not path.is_file():
        raise BackupError(f"A mentésfájl nem található: {path.name}")
    if path.stat().st_size == 0:
        raise BackupError(f"A mentésfájl üres: {path.name}")
    if expected_sha256 is not None and file_sha256(path) != expected_sha256:
        raise BackupError(f"A mentésfájl sérült (eltérő SHA-256): {path.name}")
    result = runner(["pg_restore", "--list", str(path)], capture_output=True, text=True)
    if result.returncode != 0:
        raise BackupError(f"A mentésfájl nem olvasható (pg_restore --list): {path.name}")


def restore_backup(
    path: Path, url: str, expected_sha256: str | None, runner: Runner = subprocess.run
) -> None:
    """Ellenőrzött mentés visszaállítása a cél adatbázisba (a meglévő objektumok helyére)."""
    validate_backup(path, expected_sha256, runner)
    logger.info("Visszaállítás indul: %s", path.name)
    _run(
        runner,
        [
            "pg_restore",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "--single-transaction",
            "--dbname",
            libpq_env(url)["PGDATABASE"],
            str(path),
        ],
        url,
        "A visszaállítás (pg_restore)",
    )
    logger.info("Visszaállítás kész: %s", path.name)
