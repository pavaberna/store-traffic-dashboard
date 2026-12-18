"""A karbantartó program parancssori belépési pontja (python -m maintenance)."""

import argparse
import asyncio
import json
import logging
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from maintenance.backend_client import BackendClient
from maintenance.backup import create_backup, require_tools, restore_backup
from maintenance.config import MaintenanceSettings, get_maintenance_settings
from maintenance.render_api import RenderClient
from maintenance.state import LockError, RunLock, load_state
from maintenance.verify import direct_fingerprint, ensure_match
from maintenance.workflow import (
    Context,
    WorkflowError,
    active_postgres_id,
    check_once,
    execute,
    new_run,
)

logger = logging.getLogger("footfall.maintenance")


def setup_logging(settings: MaintenanceSettings) -> None:
    """Napló a konzolra és a karbantartási naplófájlba, UTC időbélyeggel."""
    settings.maintenance_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)sZ %(levelname)s %(name)s: %(message)s")
    formatter.converter = time.gmtime
    handlers: list[logging.Handler] = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(settings.log_file, encoding="utf-8"),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)
    for noisy in ("httpx", "httpcore", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def render_client(settings: MaintenanceSettings) -> RenderClient:
    """Render kliens a beállított kulccsal."""
    if settings.render_api_key is None:
        raise WorkflowError("Hiányzik a RENDER_API_KEY")
    return RenderClient(settings.render_api_key.get_secret_value(), settings.render_api_base_url)


def backend_client(settings: MaintenanceSettings) -> BackendClient:
    """Backend kliens a karbantartási tokennel."""
    if settings.backend_maintenance_token is None:
        raise WorkflowError("Hiányzik a BACKEND_MAINTENANCE_TOKEN")
    return BackendClient(
        settings.backend_public_url, settings.backend_maintenance_token.get_secret_value()
    )


async def check_and_maybe_replace(settings: MaintenanceSettings, act: bool) -> bool:
    """Egy ellenőrzés; ha act és a döntés csere, zár alatt elindítja a cserét."""
    controller = load_state(settings.state_file)
    async with render_client(settings) as render:
        decision = await check_once(settings, render, controller)
        if not (act and decision.replace):
            return False
        try:
            with RunLock(settings.lock_file):
                controller = load_state(settings.state_file)
                if controller.run is not None:
                    logger.warning("Félbeszakadt futás van, új nem indul; használd: resume")
                    return False
                old_id = active_postgres_id(settings, controller) or ""
                controller.run = new_run(settings, old_id, decision.reason)
                async with backend_client(settings) as backend:
                    return await execute(Context(settings, render, backend, controller))
        except LockError as exc:
            logger.warning("%s", exc)
            return False


async def resume(settings: MaintenanceSettings) -> bool:
    """A félbeszakadt futás folytatása az első el nem végzett lépéstől."""
    with RunLock(settings.lock_file):
        controller = load_state(settings.state_file)
        if controller.run is None:
            logger.info("Nincs folytatandó futás")
            return True
        logger.info(
            "Folytatás: %s, kész lépések: %s",
            controller.run.run_id,
            ", ".join(controller.run.completed_steps) or "nincs",
        )
        async with render_client(settings) as render, backend_client(settings) as backend:
            return await execute(Context(settings, render, backend, controller))


async def restore_from_backup(settings: MaintenanceSettings, backup: Path) -> bool:
    """Jóváhagyott visszaállítás ellenőrzött mentésből, ha a forrásadatbázis elérhetetlen."""
    with RunLock(settings.lock_file):
        controller = load_state(settings.state_file)
        if controller.run is not None:
            logger.warning("Félbeszakadt futás van, új nem indul; használd: resume")
            return False
        old_id = active_postgres_id(settings, controller) or ""
        controller.run = new_run(
            settings, old_id, f"visszaállítás mentésből ({backup.name})", "restore", str(backup)
        )
        async with render_client(settings) as render, backend_client(settings) as backend:
            return await execute(Context(settings, render, backend, controller))


async def run_scheduler(settings: MaintenanceSettings) -> None:
    """Ütemezett, ismétlődő ellenőrzés; csere csak jóváhagyott okból indul."""
    scheduler = AsyncIOScheduler(timezone=UTC)
    scheduler.add_job(
        check_and_maybe_replace,
        "interval",
        minutes=settings.maintenance_check_interval_minutes,
        args=[settings, True],
        next_run_time=datetime.now(UTC),
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info(
        "Ütemező elindult: ellenőrzés %d percenként (leállítás: Ctrl+C)",
        settings.maintenance_check_interval_minutes,
    )
    try:
        await asyncio.Event().wait()
    finally:
        scheduler.shutdown(wait=False)


async def backup_trial(settings: MaintenanceSettings) -> bool:
    """Önálló mentés az aktív adatbázisról és próba-visszaállítás a helyi ellenőrző adatbázisba."""
    require_tools()
    if settings.local_verify_database_url is None:
        raise WorkflowError("Hiányzik a LOCAL_VERIFY_DATABASE_URL")
    controller = load_state(settings.state_file)
    postgres_id = active_postgres_id(settings, controller) or ""
    reference = datetime.now(UTC).date() - timedelta(days=1)
    async with render_client(settings) as render, backend_client(settings) as backend:
        info = await render.connection_info(postgres_id)
        expected = await backend.fingerprint(reference)
    backup = await asyncio.to_thread(
        create_backup, info["externalConnectionString"], postgres_id, settings.backup_dir
    )
    local_url = settings.local_verify_database_url.get_secret_value()
    await asyncio.to_thread(restore_backup, Path(backup.path), local_url, backup.sha256)
    actual = await asyncio.to_thread(direct_fingerprint, local_url, reference)
    ensure_match(expected, actual, "Próba-visszaállítás")
    return True


def show_status(settings: MaintenanceSettings) -> None:
    """Az állapotfájl kiírása (titkot nem tartalmaz)."""
    state = load_state(settings.state_file)
    if state.run and state.run.expected_fingerprint:
        state.run.expected_fingerprint = {"rögzítve": True}
    print(json.dumps(asdict(state), ensure_ascii=False, indent=2))


def main() -> int:
    """A parancssori argumentumok feldolgozása és a kért művelet futtatása."""
    parser = argparse.ArgumentParser(prog="python -m maintenance", description=__doc__)
    parser.add_argument(
        "command",
        choices=["check", "run", "replace", "resume", "backup", "restore", "status"],
        help="check: egy ellenőrzés; run: ütemező; replace: ellenőrzés és szükség esetén csere; "
        "resume: folytatás; backup: mentés és helyi próba; restore: visszaállítás mentésből "
        "(csak elérhetetlen forrásnál); status: állapot",
    )
    parser.add_argument("--backup", type=Path, help="a mentésfájl útvonala (restore-hoz)")
    args = parser.parse_args()
    settings = get_maintenance_settings()
    setup_logging(settings)
    try:
        if args.command == "status":
            show_status(settings)
            return 0
        if args.command == "check":
            asyncio.run(check_and_maybe_replace(settings, act=False))
            return 0
        if args.command == "run":
            asyncio.run(run_scheduler(settings))
            return 0
        if args.command == "replace":
            return 0 if asyncio.run(check_and_maybe_replace(settings, act=True)) else 1
        if args.command == "resume":
            return 0 if asyncio.run(resume(settings)) else 1
        if args.command == "restore":
            if args.backup is None:
                parser.error("a restore-hoz kötelező a --backup")
            return 0 if asyncio.run(restore_from_backup(settings, args.backup)) else 1
        return 0 if asyncio.run(backup_trial(settings)) else 1
    except KeyboardInterrupt:
        logger.info("Leállítva")
        return 0
    except (LockError, WorkflowError, RuntimeError) as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
