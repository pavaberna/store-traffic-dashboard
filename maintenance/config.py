"""A karbantartó vezérlő beállításai környezeti változókból és a .env fájlból."""

from datetime import datetime
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

NEW_DB_PLAN = "free"
NEW_DB_REGION = "frankfurt"
NEW_DB_VERSION = "16"


class MaintenanceSettings(BaseSettings):
    """A vezérlő típusos beállításai; titkot csak SecretStr mezőben tárol."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    render_api_key: SecretStr | None = None
    render_api_base_url: str = "https://api.render.com/v1"
    render_owner_id: str | None = None
    render_backend_service_id: str | None = None
    render_postgres_id: str | None = None

    backend_public_url: str = "http://localhost:8000"
    backend_maintenance_token: SecretStr | None = None
    local_verify_database_url: SecretStr | None = None

    maintenance_check_interval_minutes: int = 60
    maintenance_expiry_warning_days: int = 5
    maintenance_planned_at: datetime | None = None
    maintenance_approved_postgres_id: str | None = None
    maintenance_delete_approved_id: str | None = None
    maintenance_restore_approved_backup: str | None = None

    maintenance_dir: Path = Path("maintenance_data")
    maintenance_db_name_prefix: str = "footfall-db"
    maintenance_poll_seconds: float = 10.0
    maintenance_db_timeout_seconds: float = 900.0
    maintenance_deploy_timeout_seconds: float = 900.0
    maintenance_quiesce_timeout_seconds: float = 300.0

    @property
    def state_file(self) -> Path:
        """A tartós állapotfájl helye."""
        return self.maintenance_dir / "state.json"

    @property
    def lock_file(self) -> Path:
        """A párhuzamos futást kizáró zárfájl helye."""
        return self.maintenance_dir / "maintenance.lock"

    @property
    def backup_dir(self) -> Path:
        """A mentések könyvtára."""
        return self.maintenance_dir / "backups"

    @property
    def log_file(self) -> Path:
        """A vezérlő naplófájlja."""
        return self.maintenance_dir / "maintenance.log"


@lru_cache
def get_maintenance_settings() -> MaintenanceSettings:
    """A beállítások egyetlen, tárolt példánya."""
    return MaintenanceSettings()
