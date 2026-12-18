"""A csere eljárása lépésenként: minden lépés után tartós állapot, megszakítás után folytatható."""

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from maintenance.backend_client import BackendClient
from maintenance.backup import create_backup, require_tools, restore_backup, validate_backup
from maintenance.config import NEW_DB_PLAN, NEW_DB_REGION, NEW_DB_VERSION, MaintenanceSettings
from maintenance.decision import Decision, decide, planned_key
from maintenance.render_api import AuthError, ProviderError, RenderClient, UncertainError
from maintenance.state import ControllerState, RunState, save_state
from maintenance.verify import direct_fingerprint, ensure_match, summary

logger = logging.getLogger("footfall.maintenance.workflow")

FAILED_DEPLOY = frozenset(
    {"build_failed", "update_failed", "canceled", "deactivated", "pre_deploy_failed"}
)


class WorkflowError(RuntimeError):
    """A karbantartás egy lépése nem teljesült; a karbantartási mód bekapcsolva marad."""


@dataclass
class Context:
    """Egy futás minden függősége; a tesztek ugyanezt állítják össze helyettesítőkkel."""

    settings: MaintenanceSettings
    render: RenderClient
    backend: BackendClient
    controller: ControllerState
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    secrets: dict[str, str] = field(default_factory=dict)

    @property
    def run(self) -> RunState:
        """Az aktuális futás állapota."""
        if self.controller.run is None:
            raise WorkflowError("Nincs folyamatban lévő futás")
        return self.controller.run

    def save(self) -> None:
        """Az állapot azonnali, tartós mentése."""
        save_state(self.settings.state_file, self.controller)


def active_postgres_id(settings: MaintenanceSettings, controller: ControllerState) -> str | None:
    """Az aktív adatbázis: a legutóbbi sikeres csere eredménye, különben a beállítás."""
    return controller.active_postgres_id or settings.render_postgres_id


def missing_settings(settings: MaintenanceSettings) -> list[str]:
    """A cseréhez kötelező, de hiányzó beállítások nevei."""
    required = {
        "RENDER_API_KEY": settings.render_api_key,
        "RENDER_BACKEND_SERVICE_ID": settings.render_backend_service_id,
        "RENDER_POSTGRES_ID": settings.render_postgres_id,
        "BACKEND_MAINTENANCE_TOKEN": settings.backend_maintenance_token,
        "LOCAL_VERIFY_DATABASE_URL": settings.local_verify_database_url,
    }
    return [name for name, value in required.items() if not value]


async def check_once(
    settings: MaintenanceSettings, render: RenderClient, controller: ControllerState
) -> Decision:
    """Egy ütemezett ellenőrzés: állapot és lejárat lekérdezése, majd döntés."""
    now = datetime.now(UTC)
    if controller.run is not None:
        decision = Decision(
            False, f"félbeszakadt futás van ({controller.run.run_id}), előbb: resume"
        )
        logger.warning("Ellenőrzés: %s", decision.reason)
        return decision
    postgres_id = active_postgres_id(settings, controller)
    if not postgres_id:
        return Decision(False, "nincs megadva az aktív adatbázis azonosítója")
    try:
        database = await render.get_postgres(postgres_id)
    except AuthError as exc:
        logger.error("Ellenőrzés: %s, csere nem indul", exc)
        return Decision(False, str(exc))
    except ProviderError as exc:
        logger.warning("Ellenőrzés: a szolgáltató nem elérhető (%s), csere nem indul", exc)
        return Decision(False, "a szolgáltató nem elérhető")
    decision = decide(
        database,
        now,
        settings.maintenance_planned_at,
        settings.maintenance_expiry_warning_days,
        controller.completed_planned,
        settings.maintenance_approved_postgres_id,
    )
    logger.info(
        "Ellenőrzés (%s): állapot=%s, lejárat=%s -> %s: %s",
        postgres_id,
        (database or {}).get("status"),
        (database or {}).get("expiresAt"),
        "CSERE" if decision.replace else "nincs teendő",
        decision.reason,
    )
    return decision


def new_run(
    settings: MaintenanceSettings,
    old_postgres_id: str,
    reason: str,
    mode: str = "replace",
    backup_path: str | None = None,
) -> RunState:
    """Új futás: azonosító, ok, hivatkozási nap és az új példány előre rögzített neve."""
    now = datetime.now(UTC)
    run_id = f"{now:%Y%m%d-%H%M%S}"
    return RunState(
        run_id=run_id,
        reason=reason,
        started_at=now.isoformat(),
        old_postgres_id=old_postgres_id,
        reference_date=(now.date() - timedelta(days=1)).isoformat(),
        mode=mode,
        planned_key=(
            planned_key(settings.maintenance_planned_at) if mode == "replace" else None
        ),
        new_postgres_name=f"{settings.maintenance_db_name_prefix}-{run_id}",
        backup_path=backup_path,
    )


async def _wait_for(
    ctx: Context, what: str, timeout: float, probe: Callable[[], Awaitable[bool]]
) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        if await probe():
            return
        if asyncio.get_running_loop().time() >= deadline:
            raise WorkflowError(f"Időtúllépés: {what} ({int(timeout)} mp)")
        await ctx.sleep(ctx.settings.maintenance_poll_seconds)


async def _deploy_and_wait(ctx: Context, expect_maintenance: bool) -> None:
    service_id = ctx.settings.render_backend_service_id or ""
    deploy_id = await ctx.render.trigger_deploy(service_id)
    if deploy_id is None:
        latest = await ctx.render.latest_deploy(service_id)
        deploy_id = latest["id"] if latest else None
    if deploy_id is None:
        raise WorkflowError("A telepítés azonosítója nem állapítható meg")
    ctx.run.deploy_id = deploy_id
    ctx.save()
    logger.info("Telepítés elindítva: %s", deploy_id)

    async def deploy_live() -> bool:
        status = (await ctx.render.get_deploy(service_id, deploy_id)).get("status")
        if status in FAILED_DEPLOY:
            raise WorkflowError(f"A telepítés sikertelen: {status}")
        return status == "live"

    await _wait_for(
        ctx, "a telepítés élesítése", ctx.settings.maintenance_deploy_timeout_seconds, deploy_live
    )

    async def mode_matches() -> bool:
        try:
            health = await ctx.backend.health()
        except Exception:
            return False
        return health.get("maintenance_mode") is expect_maintenance

    await _wait_for(
        ctx, "a backend új állapota", ctx.settings.maintenance_deploy_timeout_seconds, mode_matches
    )
    logger.info("Telepítés élő, karbantartási mód: %s", "be" if expect_maintenance else "ki")


async def _set_maintenance_mode(ctx: Context, enabled: bool) -> None:
    await ctx.render.update_env_var(
        ctx.settings.render_backend_service_id or "",
        "MAINTENANCE_MODE",
        "true" if enabled else "false",
    )
    await _deploy_and_wait(ctx, expect_maintenance=enabled)


async def _connection(ctx: Context, postgres_id: str, kind: str) -> str:
    key = f"{postgres_id}:{kind}"
    if key not in ctx.secrets:
        info = await ctx.render.connection_info(postgres_id)
        ctx.secrets[key] = info[kind]
    return ctx.secrets[key]


async def step_preflight(ctx: Context) -> None:
    """Beállítások, jogosultságok, eszközök, mentési könyvtár és a csere tervének ellenőrzése."""
    run, settings = ctx.run, ctx.settings
    missing = missing_settings(settings)
    if missing:
        raise WorkflowError("Hiányzó beállítások: " + ", ".join(missing))
    require_tools()
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    probe_file = Path(settings.backup_dir) / ".write-test"
    probe_file.write_text("ok", encoding="utf-8")
    probe_file.unlink()
    await ctx.render.get_service(settings.render_backend_service_id or "")
    old = await ctx.render.get_postgres(run.old_postgres_id)
    if old is None:
        raise WorkflowError(f"A régi adatbázis nem található: {run.old_postgres_id}")
    if settings.maintenance_approved_postgres_id != run.old_postgres_id:
        raise WorkflowError("Nincs előzetes jóváhagyás a cserére ehhez az azonosítóhoz")
    if settings.maintenance_delete_approved_id != run.old_postgres_id:
        raise WorkflowError("Nincs kifejezett törlési jóváhagyás ehhez az azonosítóhoz")
    run.owner_id = (old.get("owner") or {}).get("id") or settings.render_owner_id
    if not run.owner_id:
        raise WorkflowError("A tulajdonos azonosítója nem állapítható meg")
    run.ip_allow_list = [
        {"cidrBlock": item["cidrBlock"], "description": item.get("description", "")}
        for item in old.get("ipAllowList") or []
    ]
    status = await ctx.backend.status()
    if not status.get("db_ok"):
        raise WorkflowError("A backend nem éri el az adatbázist, a csere nem indul")
    current_mode = "true" if status.get("maintenance_mode") else "false"
    await ctx.render.update_env_var(
        settings.render_backend_service_id or "", "MAINTENANCE_MODE", current_mode
    )
    logger.info("A környezeti változók írási joga rendben (változatlan érték visszaírva)")
    logger.info(
        "Előellenőrzés rendben. Régi: %s (%s, %s, PostgreSQL %s). Új terv: %s, %s, "
        "PostgreSQL %s, név: %s",
        run.old_postgres_id,
        old.get("plan"),
        old.get("region"),
        old.get("version"),
        NEW_DB_PLAN,
        NEW_DB_REGION,
        NEW_DB_VERSION,
        run.new_postgres_name,
    )


async def step_maintenance_on(ctx: Context) -> None:
    """Karbantartási mód bekapcsolása környezeti változóval és új telepítéssel."""
    await _set_maintenance_mode(ctx, enabled=True)


async def step_quiesce(ctx: Context) -> None:
    """Várakozás, amíg nincs futó írás és import."""

    async def idle() -> bool:
        status = await ctx.backend.status()
        logger.info(
            "Írások: %s, futó importok: %s",
            status.get("in_flight_writes"),
            status.get("running_imports"),
        )
        return (
            status.get("maintenance_mode") is True
            and status.get("in_flight_writes") == 0
            and status.get("running_imports") == 0
        )

    await _wait_for(
        ctx, "a futó írások befejeződése", ctx.settings.maintenance_quiesce_timeout_seconds, idle
    )


async def step_expected_fingerprint(ctx: Context) -> None:
    """A régi adatbázis ujjlenyomata a backenden át: ehhez mérünk minden későbbi állapotot."""
    fingerprint = await ctx.backend.fingerprint(date.fromisoformat(ctx.run.reference_date))
    if not any(info["count"] for info in fingerprint.get("tables", {}).values()):
        raise WorkflowError("A régi adatbázis üresnek látszik, a csere nem folytatódik")
    ctx.run.expected_fingerprint = fingerprint
    logger.info("Várt ujjlenyomat rögzítve (%s)", summary(fingerprint))


async def step_backup(ctx: Context) -> None:
    """Végső mentés a régi adatbázisról."""
    url = await _connection(ctx, ctx.run.old_postgres_id, "externalConnectionString")
    info = await asyncio.to_thread(
        create_backup, url, ctx.run.old_postgres_id, ctx.settings.backup_dir
    )
    ctx.run.backup_path = info.path
    ctx.run.backup_sha256 = info.sha256


async def step_verify_local(ctx: Context) -> None:
    """Próba-visszaállítás a helyi ellenőrző adatbázisba, ugyanazzal a függvénnyel."""
    local_url = ctx.settings.local_verify_database_url
    if local_url is None:
        raise WorkflowError("Hiányzik a LOCAL_VERIFY_DATABASE_URL")
    await asyncio.to_thread(
        restore_backup,
        Path(ctx.run.backup_path or ""),
        local_url.get_secret_value(),
        ctx.run.backup_sha256,
    )
    actual = await asyncio.to_thread(
        direct_fingerprint,
        local_url.get_secret_value(),
        date.fromisoformat(ctx.run.reference_date),
    )
    ensure_match(ctx.run.expected_fingerprint or {}, actual, "Helyi próba-visszaállítás")


async def step_delete_old(ctx: Context) -> None:
    """A régi példány törlése (csak kifejezett jóváhagyással), majd a törlés megerősítése."""
    old_id = ctx.run.old_postgres_id
    if ctx.run.mode == "restore" and await ctx.render.get_postgres(old_id) is None:
        logger.info("A régi adatbázis már nem létezik, nincs mit törölni: %s", old_id)
        return
    if ctx.settings.maintenance_delete_approved_id != old_id:
        raise WorkflowError("Nincs kifejezett törlési jóváhagyás ehhez az azonosítóhoz")
    deleted = await ctx.render.delete_postgres(old_id)
    logger.info("Régi adatbázis törlése %s: %s", "kérve" if deleted else "már megtörtént", old_id)

    async def gone() -> bool:
        return await ctx.render.get_postgres(old_id) is None

    await _wait_for(ctx, "a törlés megerősítése", ctx.settings.maintenance_db_timeout_seconds, gone)
    logger.info("A régi adatbázis törlése megerősítve: %s", old_id)


async def _reconcile_created(ctx: Context) -> bool:
    found = await ctx.render.find_postgres_by_name(
        ctx.run.new_postgres_name or "", ctx.run.owner_id or ""
    )
    if len(found) > 1:
        raise WorkflowError(f"Több példány is létezik ezzel a névvel: {ctx.run.new_postgres_name}")
    if found:
        ctx.run.new_postgres_id = found[0]["id"]
        ctx.save()
        logger.info("Korábban létrehozott példány megtalálva: %s", ctx.run.new_postgres_id)
        return True
    return False


async def step_create_new(ctx: Context) -> None:
    """Új példány létrehozása; előbb egyeztet, hogy egy korábbi kérés nem hozta-e már létre."""
    run = ctx.run
    if run.new_postgres_id or await _reconcile_created(ctx):
        return
    body: dict[str, Any] = {
        "name": run.new_postgres_name,
        "ownerId": run.owner_id,
        "plan": NEW_DB_PLAN,
        "region": NEW_DB_REGION,
        "version": NEW_DB_VERSION,
        "databaseName": "footfall",
        "databaseUser": "footfall",
    }
    if run.ip_allow_list:
        body["ipAllowList"] = run.ip_allow_list
    try:
        created = await ctx.render.create_postgres(body)
    except UncertainError:
        if await _reconcile_created(ctx):
            return
        raise WorkflowError(
            "A létrehozás eredménye bizonytalan, és a példány nem látszik; "
            "a resume előbb újra egyeztet"
        ) from None
    run.new_postgres_id = created["id"]
    ctx.save()
    logger.info("Új adatbázis létrehozva: %s (%s)", run.new_postgres_id, run.new_postgres_name)


async def step_wait_new(ctx: Context) -> None:
    """Várakozás, amíg az új példány elérhető."""
    new_id = ctx.run.new_postgres_id or ""

    async def available() -> bool:
        database = await ctx.render.get_postgres(new_id)
        status = (database or {}).get("status")
        logger.info("Új adatbázis állapota: %s", status)
        return status == "available"

    await _wait_for(
        ctx, "az új adatbázis elérhetővé válása", ctx.settings.maintenance_db_timeout_seconds,
        available,
    )


async def step_restore_new(ctx: Context) -> None:
    """A mentés visszaállítása az új példányba és tartalmi ellenőrzése."""
    new_id = ctx.run.new_postgres_id or ""
    url = await _connection(ctx, new_id, "externalConnectionString")
    await asyncio.to_thread(
        restore_backup, Path(ctx.run.backup_path or ""), url, ctx.run.backup_sha256
    )
    actual = await asyncio.to_thread(
        direct_fingerprint, url, date.fromisoformat(ctx.run.reference_date)
    )
    ensure_match(ctx.run.expected_fingerprint or {}, actual, "Új példány")


async def step_switch(ctx: Context) -> None:
    """A backend átállítása az új példányra (DATABASE_URL), telepítés, karbantartás marad."""
    url = await _connection(ctx, ctx.run.new_postgres_id or "", "internalConnectionString")
    service_id = ctx.settings.render_backend_service_id or ""
    await ctx.render.update_env_var(service_id, "DATABASE_URL", url)
    logger.info("DATABASE_URL átállítva az új példányra: %s", ctx.run.new_postgres_id)
    await _deploy_and_wait(ctx, expect_maintenance=True)


async def step_verify_switch(ctx: Context) -> None:
    """Utóellenőrzés a backenden át: ujjlenyomat, próbaírás, és a szokásos írás még tiltott."""
    actual = await ctx.backend.fingerprint(date.fromisoformat(ctx.run.reference_date))
    ensure_match(ctx.run.expected_fingerprint or {}, actual, "Backend az új példányon")
    probe = await ctx.backend.probe(ctx.run.run_id)
    if probe.get("run_id") != ctx.run.run_id:
        raise WorkflowError("A próbaírás visszaolvasása nem egyezik")
    logger.info("Próbaírás rendben: %s", probe.get("run_id"))
    if not await ctx.backend.writes_blocked():
        raise WorkflowError("A szokásos írás nincs tiltva, pedig karbantartás van")
    logger.info("A szokásos írások továbbra is tiltva (503)")


async def step_record_success(ctx: Context) -> None:
    """Az új aktív példány és a teljesített kérés tartós rögzítése."""
    run, controller = ctx.run, ctx.controller
    controller.active_postgres_id = run.new_postgres_id
    if run.planned_key and run.planned_key not in controller.completed_planned:
        controller.completed_planned.append(run.planned_key)
    logger.info(
        "Sikeres csere rögzítve: %s -> %s. Írd át a .env-ben: RENDER_POSTGRES_ID=%s",
        run.old_postgres_id,
        run.new_postgres_id,
        run.new_postgres_id,
    )


async def step_maintenance_off(ctx: Context) -> None:
    """Karbantartási mód kikapcsolása és telepítés."""
    await _set_maintenance_mode(ctx, enabled=False)


async def step_restore_preflight(ctx: Context) -> None:
    """Visszaállítás mentésből: jóváhagyás, ellenőrzött mentés, és a forrás valóban elérhetetlen."""
    run, settings = ctx.run, ctx.settings
    missing = missing_settings(settings)
    if missing:
        raise WorkflowError("Hiányzó beállítások: " + ", ".join(missing))
    path = Path(run.backup_path or "")
    if settings.maintenance_restore_approved_backup != path.name:
        raise WorkflowError(f"Nincs jóváhagyás a visszaállításra ebből a mentésből: {path.name}")
    meta_path = path.with_suffix(".json")
    if not path.is_file() or not meta_path.is_file():
        raise WorkflowError(f"A mentés vagy a metaadat-fájlja nem található: {path.name}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    old = await ctx.render.get_postgres(run.old_postgres_id)
    if old is not None and old.get("status") == "available":
        raise WorkflowError(
            "A forrásadatbázis elérhető; ilyenkor a szokásos csere kell (friss mentéssel)"
        )
    service = await ctx.render.get_service(settings.render_backend_service_id or "")
    run.owner_id = (
        ((old or {}).get("owner") or {}).get("id")
        or service.get("ownerId")
        or settings.render_owner_id
    )
    if not run.owner_id:
        raise WorkflowError("A tulajdonos azonosítója nem állapítható meg")
    run.ip_allow_list = [
        {"cidrBlock": item["cidrBlock"], "description": item.get("description", "")}
        for item in (old or {}).get("ipAllowList") or []
    ] or [{"cidrBlock": "0.0.0.0/0", "description": "everywhere"}]
    require_tools()
    await asyncio.to_thread(validate_backup, path, meta.get("sha256"))
    run.backup_sha256 = meta.get("sha256")
    logger.warning(
        "Visszaállítás mentésből: a mentés %s-kor készült (forrás: %s). Az azóta történt "
        "változások hiányozni fognak. Forrás állapota: %s",
        meta.get("created_at"),
        meta.get("source_id"),
        (old or {}).get("status", "nem létezik"),
    )


async def step_expected_from_backup(ctx: Context) -> None:
    """A mentés helyi visszaállítása; a várt ujjlenyomat ebből a tartalomból készül."""
    local_url = ctx.settings.local_verify_database_url
    if local_url is None:
        raise WorkflowError("Hiányzik a LOCAL_VERIFY_DATABASE_URL")
    await asyncio.to_thread(
        restore_backup,
        Path(ctx.run.backup_path or ""),
        local_url.get_secret_value(),
        ctx.run.backup_sha256,
    )
    fingerprint = await asyncio.to_thread(
        direct_fingerprint,
        local_url.get_secret_value(),
        date.fromisoformat(ctx.run.reference_date),
    )
    if not any(info["count"] for info in fingerprint.get("tables", {}).values()):
        raise WorkflowError("A mentés üres adatbázist tartalmaz, nem folytatjuk")
    ctx.run.expected_fingerprint = fingerprint
    logger.info("Várt ujjlenyomat a mentésből (%s)", summary(fingerprint))


RESTORE_STEPS: list[tuple[str, Callable[[Context], Awaitable[None]]]] = [
    ("restore_preflight", step_restore_preflight),
    ("maintenance_on", step_maintenance_on),
    ("quiesce", step_quiesce),
    ("expected_from_backup", step_expected_from_backup),
    ("delete_old", step_delete_old),
    ("create_new", step_create_new),
    ("wait_new", step_wait_new),
    ("restore_new", step_restore_new),
    ("switch", step_switch),
    ("verify_switch", step_verify_switch),
    ("record_success", step_record_success),
    ("maintenance_off", step_maintenance_off),
]


STEPS: list[tuple[str, Callable[[Context], Awaitable[None]]]] = [
    ("preflight", step_preflight),
    ("maintenance_on", step_maintenance_on),
    ("quiesce", step_quiesce),
    ("expected_fingerprint", step_expected_fingerprint),
    ("backup", step_backup),
    ("verify_local", step_verify_local),
    ("delete_old", step_delete_old),
    ("create_new", step_create_new),
    ("wait_new", step_wait_new),
    ("restore_new", step_restore_new),
    ("switch", step_switch),
    ("verify_switch", step_verify_switch),
    ("record_success", step_record_success),
    ("maintenance_off", step_maintenance_off),
]


def failure_note(step: str, completed: list[str]) -> str:
    """Mi maradt a felhőben a megállás után (a hibaüzenet kiegészítése)."""
    if step == "maintenance_on":
        return (
            "A MAINTENANCE_MODE a Renderen már true lehet, de az élő backend még nem fut "
            "karbantartási módban; a resume-ig ne indíts telepítést."
        )
    if "maintenance_on" not in completed:
        return "A felhőben semmi nem változott."
    if "maintenance_off" in completed:
        return "A karbantartási mód már ki van kapcsolva."
    backup = " A mentés megmaradt." if "backup" in completed else ""
    return "A karbantartási mód bekapcsolva marad." + backup


async def execute(ctx: Context) -> bool:
    """A még hiányzó lépések futtatása sorrendben; hibánál megáll, az állapot megmarad."""
    run = ctx.run
    run.status, run.error = "running", None
    ctx.save()
    logger.info("Karbantartás %s: %s", run.run_id, run.reason)
    for name, step in RESTORE_STEPS if run.mode == "restore" else STEPS:
        if name in run.completed_steps:
            continue
        logger.info("Lépés indul: %s", name)
        try:
            await step(ctx)
        except Exception as exc:
            run.status, run.error = "failed", f"{name}: {exc}"
            ctx.save()
            logger.error(
                "A karbantartás megállt a(z) %s lépésnél: %s. %s Az állapot megmaradt. "
                "Folytatás: python -m maintenance resume",
                name,
                exc,
                failure_note(name, run.completed_steps),
            )
            return False
        run.completed_steps.append(name)
        ctx.save()
        logger.info("Lépés kész: %s", name)
    run.status, run.finished_at = "completed", datetime.now(UTC).isoformat()
    ctx.controller.history.append(
        {
            "run_id": run.run_id,
            "mode": run.mode,
            "reason": run.reason,
            "old_postgres_id": run.old_postgres_id,
            "new_postgres_id": run.new_postgres_id,
            "backup_path": run.backup_path,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
        }
    )
    ctx.controller.run = None
    ctx.save()
    logger.info("Karbantartás sikeresen befejeződött: %s (pid %d)", run.run_id, os.getpid())
    return True
