"""Az alkalmazás beállításai környezeti változókból és az opcionális .env fájlból."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """A backend típusos beállításai; minden mező a nagybetűs nevű env változóból jön."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr | None = None
    simulator_base_url: str | None = None
    maintenance_token: SecretStr | None = None

    maintenance_mode: bool = False
    auto_import_enabled: bool = False

    sim_seed: int = 20261101
    sim_failure_rate: float = 0.0
    sim_latency_ms: int = 0
    sim_anomaly_rate: float = 0.02

    log_level: str = "INFO"
    app_version: str = "0.1.0"


@lru_cache
def get_settings() -> Settings:
    """Visszaadja a beállításokat; csak egyszer hozza létre, utána a tárolt példányt adja."""
    return Settings()
