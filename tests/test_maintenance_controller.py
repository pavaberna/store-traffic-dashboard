"""A karbantartó vezérlő egységtesztjei helyettesített szolgáltatói válaszokkal."""

import asyncio
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from maintenance.backend_client import BackendClient
from maintenance.backup import BackupError, libpq_env, validate_backup
from maintenance.config import MaintenanceSettings
from maintenance.decision import decide
from maintenance.render_api import AuthError, ProviderError, QuotaError, RenderClient
from maintenance.state import ControllerState, LockError, RunLock, RunState, load_state
from maintenance.workflow import (
    Context,
    WorkflowError,
    check_once,
    failure_note,
    step_create_new,
    step_restore_preflight,
)

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
OLD_ID = "dpg-old"
DB = {"id": OLD_ID, "status": "available", "expiresAt": "2027-01-10T00:00:00Z"}


def render(handler, max_attempts: int = 3) -> RenderClient:
    """Render kliens helyettesített HTTP-réteggel, várakozás nélküli újrapróbálással."""
    return RenderClient(
        "teszt-kulcs",
        "https://render.test/v1",
        transport=httpx.MockTransport(handler),
        max_attempts=max_attempts,
        backoff_seconds=0,
    )


def settings(tmp_path: Path) -> MaintenanceSettings:
    """Beállítások ideiglenes könyvtárral, a .env figyelmen kívül hagyásával."""
    return MaintenanceSettings(
        _env_file=None,
        maintenance_dir=tmp_path,
        render_postgres_id=OLD_ID,
        maintenance_approved_postgres_id=OLD_ID,
    )


def test_transient_provider_error_is_retried() -> None:
    """Átmeneti 503 után a második próbálkozás sikeres."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json=DB)

    async def scenario() -> dict | None:
        async with render(handler) as client:
            return await client.get_postgres(OLD_ID)

    assert asyncio.run(scenario()) == DB
    assert len(calls) == 2


def test_retries_are_bounded() -> None:
    """Tartós hibánál véges számú próbálkozás után ProviderError."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ConnectError("nincs kapcsolat")

    async def scenario() -> None:
        async with render(handler) as client:
            await client.get_postgres(OLD_ID)

    with pytest.raises(ProviderError):
        asyncio.run(scenario())
    assert len(calls) == 3


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, {}, AuthError),
        (403, {}, AuthError),
        (402, {}, QuotaError),
        (400, {"message": "free tier database limit reached"}, QuotaError),
    ],
)
def test_auth_and_quota_errors_are_not_retried(status: int, body: dict, error: type) -> None:
    """Jogosultsági és kvótahiba azonnal megáll, nincs újrapróbálás."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json=body)

    async def scenario() -> None:
        async with render(handler) as client:
            await client.create_postgres({"name": "x"})

    with pytest.raises(error):
        asyncio.run(scenario())
    assert len(calls) == 1


def test_connection_error_does_not_trigger_replacement(tmp_path: Path) -> None:
    """Ha a szolgáltató nem érhető el, a döntés: nincs csere."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nincs kapcsolat")

    async def scenario():
        async with render(handler) as client:
            return await check_once(settings(tmp_path), client, ControllerState())

    assert asyncio.run(scenario()).replace is False


def test_decision_rules() -> None:
    """Tervezett időpont, lejárat, jóváhagyás és a teljesített kérés kezelése."""
    planned = NOW - timedelta(minutes=5)
    assert decide(DB, NOW, planned, 5, [], OLD_ID).replace is True
    assert decide(DB, NOW, planned, 5, [planned.isoformat()], OLD_ID).replace is False
    assert decide(DB, NOW, planned, 5, [], "dpg-masik").replace is False
    assert decide(DB, NOW, NOW + timedelta(hours=1), 5, [], OLD_ID).replace is False
    soon = {**DB, "expiresAt": "2026-12-20T00:00:00Z"}
    assert decide(soon, NOW, None, 5, [], OLD_ID).replace is True
    assert decide({**soon, "status": "creating"}, NOW, None, 5, [], OLD_ID).replace is False
    assert decide({}, NOW, planned, 5, [], OLD_ID).replace is False
    assert decide(None, NOW, planned, 5, [], OLD_ID).replace is False


def test_missing_backup_is_rejected(tmp_path: Path) -> None:
    """Hiányzó mentésfájlból nem indul visszaállítás."""
    with pytest.raises(BackupError, match="nem található"):
        validate_backup(tmp_path / "nincs.dump", None)


def test_corrupt_backup_is_rejected(tmp_path: Path) -> None:
    """Megváltozott tartalmú mentés: eltérő SHA-256."""
    path = tmp_path / "mentes.dump"
    path.write_bytes(b"PGDMP eredeti")
    expected = "0" * 64
    with pytest.raises(BackupError, match="sérült"):
        validate_backup(path, expected)


def test_unreadable_backup_is_rejected(tmp_path: Path) -> None:
    """Ha a pg_restore nem tudja olvasni a fájlt, a mentés hibás."""
    path = tmp_path / "mentes.dump"
    path.write_bytes(b"nem mentes")

    def failing_runner(args, **kwargs) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(args, 1, "", "input file does not appear valid")

    with pytest.raises(BackupError, match="nem olvasható"):
        validate_backup(path, None, runner=failing_runner)


def test_password_goes_to_environment_not_arguments() -> None:
    """A jelszó környezeti változóba kerül; távoli gépnél kötelező a titkosított kapcsolat."""
    env = libpq_env("postgresql://felhasznalo:titok@dpg-x.frankfurt-postgres.render.com/adatb")
    assert env["PGPASSWORD"] == "titok"
    assert env["PGDATABASE"] == "adatb"
    assert env["PGSSLMODE"] == "require"


def _run_state() -> RunState:
    return RunState(
        run_id="20261218-120000",
        reason="teszt",
        started_at=NOW.isoformat(),
        old_postgres_id=OLD_ID,
        reference_date="2026-12-17",
        owner_id="tea-1",
        new_postgres_name="footfall-db-20261218-120000",
    )


def test_rerun_after_interrupted_create_does_not_create_twice(tmp_path: Path) -> None:
    """Megszakadt létrehozás után a megismételt lépés megtalálja a példányt, nem hoz létre újat."""
    created = {"id": "dpg-uj", "name": "footfall-db-20261218-120000"}
    posts, lists = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            posts.append(request)
            raise httpx.ReadTimeout("a válasz elveszett")
        lists.append(request)
        if len(posts) == 0:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[{"postgres": created, "cursor": "c"}])

    controller = ControllerState(run=_run_state())

    async def scenario() -> None:
        async with render(handler) as client, BackendClient("http://backend.test", "t") as be:
            ctx = Context(settings(tmp_path), client, be, controller)
            await step_create_new(ctx)
            controller.run.new_postgres_id = None
            await step_create_new(ctx)

    asyncio.run(scenario())
    assert len(posts) == 1
    assert controller.run.new_postgres_id == "dpg-uj"
    saved = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert saved["run"]["new_postgres_id"] == "dpg-uj"


def test_create_is_skipped_when_id_already_recorded(tmp_path: Path) -> None:
    """Ha az állapotban már van új azonosító, a lépés semmilyen kérést nem küld."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500)

    run = _run_state()
    run.new_postgres_id = "dpg-uj"

    async def scenario() -> None:
        async with render(handler) as client, BackendClient("http://backend.test", "t") as be:
            await step_create_new(Context(settings(tmp_path), client, be, ControllerState(run=run)))

    asyncio.run(scenario())
    assert calls == []


def test_state_survives_reload_and_lock_is_exclusive(tmp_path: Path) -> None:
    """Az állapot visszaolvasható, és egyszerre csak egy futás szerezheti meg a zárat."""
    lock = tmp_path / "maintenance.lock"
    with RunLock(lock):
        with pytest.raises(LockError):
            with RunLock(lock):
                pass
    assert not lock.exists()
    assert load_state(tmp_path / "nincs.json").run is None


def test_failure_note_tells_what_changed_in_the_cloud() -> None:
    """A hibaüzenet csak akkor állítja, hogy a karbantartás bekapcsolva marad, ha így van."""
    assert "semmi nem változott" in failure_note("preflight", [])
    assert "true lehet" in failure_note("maintenance_on", ["preflight"])
    note = failure_note("restore_new", ["preflight", "maintenance_on", "backup"])
    assert "bekapcsolva marad" in note and "mentés megmaradt" in note


def _restore_context(tmp_path: Path, handler, approved: str | None) -> tuple[Context, Path]:
    backup = tmp_path / "20261218T175124Z_dpg-old.dump"
    backup.write_bytes(b"PGDMP")
    backup.with_suffix(".json").write_text(
        json.dumps({"sha256": "x", "created_at": "2026-12-18T17:51:24+00:00"}), encoding="utf-8"
    )
    config = settings(tmp_path).model_copy(
        update={
            "render_api_key": "k",
            "render_backend_service_id": "srv-1",
            "backend_maintenance_token": "t",
            "local_verify_database_url": "postgresql://u:p@localhost/v",
            "maintenance_restore_approved_backup": approved,
        }
    )
    run = _run_state()
    run.mode, run.backup_path = "restore", str(backup)
    ctx = Context(
        config,
        render(handler),
        BackendClient("http://backend.test", "t"),
        ControllerState(run=run),
    )
    return ctx, backup


def test_restore_requires_approval_for_the_exact_backup(tmp_path: Path) -> None:
    """Jóváhagyás nélkül (vagy másik mentésre szóló jóváhagyással) nincs visszaállítás."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(404)

    ctx, _ = _restore_context(tmp_path, handler, approved="masik.dump")
    with pytest.raises(WorkflowError, match="Nincs jóváhagyás"):
        asyncio.run(step_restore_preflight(ctx))
    assert calls == []


def test_restore_is_refused_while_source_is_available(tmp_path: Path) -> None:
    """Ha a forrás elérhető, mentésből nem állítunk vissza (régebbi adat felülírná a frisset)."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=DB)

    ctx, backup = _restore_context(tmp_path, handler, approved=None)
    ctx.settings.maintenance_restore_approved_backup = backup.name
    with pytest.raises(WorkflowError, match="elérhető"):
        asyncio.run(step_restore_preflight(ctx))


def test_restore_stops_without_backup_file(tmp_path: Path) -> None:
    """Hiányzó mentésnél a visszaállítás meg sem kezdődik."""
    ctx, backup = _restore_context(tmp_path, lambda request: httpx.Response(404), None)
    ctx.settings.maintenance_restore_approved_backup = backup.name
    backup.unlink()
    with pytest.raises(WorkflowError, match="nem található"):
        asyncio.run(step_restore_preflight(ctx))
