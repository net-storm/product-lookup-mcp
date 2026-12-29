from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True)

    data_dir: Path = Field(default=Path("data"), validation_alias="PRODUCT_LOOKUP_DATA_DIR")
    allow_writes: bool = Field(default=False, validation_alias="PRODUCT_LOOKUP_ALLOW_WRITES")

    # chp.co.il provider: off unless explicitly enabled. Names and sizes only, never prices.
    chp_enabled: bool = Field(default=False, validation_alias="PRODUCT_LOOKUP_CHP_ENABLED")
    chp_delay_seconds: float = Field(default=1.5, ge=0, validation_alias="PRODUCT_LOOKUP_CHP_DELAY_SECONDS")
    timeout_seconds: float = Field(default=30, gt=0, validation_alias="PRODUCT_LOOKUP_TIMEOUT_SECONDS")
    not_found_ttl_days: int = Field(default=7, ge=0, validation_alias="PRODUCT_LOOKUP_NOT_FOUND_TTL_DAYS")
    max_barcodes_per_call: int = Field(default=30, ge=1, validation_alias="PRODUCT_LOOKUP_MAX_BARCODES")

    # "stdio" (local client) or "http" (Streamable HTTP for a remote connector).
    transport: Literal["stdio", "http"] = Field(default="stdio", validation_alias="PRODUCT_LOOKUP_TRANSPORT")
    http_host: str = Field(default="127.0.0.1", validation_alias="PRODUCT_LOOKUP_HTTP_HOST")
    http_port: int = Field(default=8000, validation_alias="PRODUCT_LOOKUP_HTTP_PORT")
    http_path: str = Field(default="/mcp", validation_alias="PRODUCT_LOOKUP_HTTP_PATH")
    http_token: str = Field(default="", validation_alias="PRODUCT_LOOKUP_HTTP_TOKEN")
    # Public host names (comma separated), e.g. "lookup.example.org".
    allowed_hosts: str = Field(default="", validation_alias="PRODUCT_LOOKUP_ALLOWED_HOSTS")


@lru_cache
def get_settings() -> Settings:
    return Settings()
