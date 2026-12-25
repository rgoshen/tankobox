"""Settings read from ``TANKOBOX_*`` environment variables."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # An empty variable would otherwise turn a folder into the current directory.
    model_config = SettingsConfigDict(env_prefix="TANKOBOX_", env_ignore_empty=True)

    config_dir: Path = Path("/config")
    libraries_dir: Path = Path("/libraries")
    output_dir: Path = Path("/output")
    port: int = Field(default=8080, ge=1, le=65535)
    scan_interval_minutes: int = Field(default=60, ge=1)
    # Given as a JSON list, for example ["10.0.0.1"].
    trusted_proxies: list[str] = Field(default_factory=list)

    @property
    def database_path(self) -> Path:
        return self.config_dir / "tankobox.db"
