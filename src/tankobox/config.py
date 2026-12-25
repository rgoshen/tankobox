"""Settings read from ``TANKOBOX_*`` environment variables."""

import ipaddress
import json
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_PROXIES_EXPECTED = (
    "expected IP addresses or networks separated by commas, such as 10.0.0.1, 172.16.0.0/12"
)


class Settings(BaseSettings):
    # An empty variable would otherwise turn a folder into the current directory.
    model_config = SettingsConfigDict(env_prefix="TANKOBOX_", env_ignore_empty=True)

    config_dir: Path = Path("/config")
    libraries_dir: Path = Path("/libraries")
    output_dir: Path = Path("/output")
    # The built web app. This is where ``pnpm --dir web build`` leaves it in a checkout.
    web_dir: Path = Path(__file__).parents[2] / "web" / "dist"
    port: int = Field(default=8080, ge=1, le=65535)
    scan_interval_minutes: int = Field(default=60, ge=1)
    # Addresses or networks separated by commas, or a JSON list.
    trusted_proxies: Annotated[list[str], NoDecode] = Field(default_factory=list)

    @field_validator("trusted_proxies", mode="before")
    @classmethod
    def _addresses(cls, value: object) -> list[str]:
        if isinstance(value, str):
            if value.strip().startswith("["):
                try:
                    value = json.loads(value)
                except json.JSONDecodeError:
                    raise ValueError(_PROXIES_EXPECTED) from None
            else:
                value = [part.strip() for part in value.split(",") if part.strip()]
        if not isinstance(value, list):
            raise ValueError(_PROXIES_EXPECTED)
        for entry in value:
            try:
                if not isinstance(entry, str):
                    raise ValueError
                ipaddress.ip_network(entry, strict=False)
            except ValueError:
                raise ValueError(_PROXIES_EXPECTED) from None
        return value

    @property
    def database_path(self) -> Path:
        return self.config_dir / "tankobox.db"
