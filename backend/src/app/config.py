"""Settings. Read from environment variables only; nothing here opens a file."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: SecretStr
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_connect_timeout_s: int = Field(default=3, ge=1, le=30)

    # Signs table QR codes. Changing it makes every printed code useless.
    table_token_key: SecretStr = Field(min_length=32)
    # The address people open. Used in QR links and as the only accepted Origin.
    web_origin: str = Field(pattern=r"^https?://[^/]+$")
    cookie_secure: bool = True
    # Header with the real client address, set by the edge proxy. It must be one the
    # edge always overwrites, or anyone can fake their address. Empty: use the socket.
    client_ip_header: str = ""

    staff_session_hours: int = Field(default=12, ge=1, le=24)
    diner_session_hours: int = Field(default=6, ge=1, le=24)

    # How often an idle live screen hears from us. Its "connection lost" alarm depends on it.
    stream_beat_s: float = Field(default=5, gt=0, le=20)

    # Requests per minute. The per-address limit is high on purpose: everyone on the
    # restaurant's Wi-Fi shares one address.
    rate_ip_per_min: int = Field(default=900, ge=1)
    rate_session_per_min: int = Field(default=150, ge=1)
    rate_login_ip_per_min: int = Field(default=20, ge=1)
    rate_login_user_per_min: int = Field(default=6, ge=1)
    rate_scan_ip_per_min: int = Field(default=60, ge=1)

    @field_validator("database_url")
    @classmethod
    def _postgres_only(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql://"):
            raise ValueError("DATABASE_URL must start with postgresql://")
        return value


class MigrationSettings(BaseSettings):
    """Only the migrate and seed commands need the owner role."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    owner_database_url: SecretStr


@lru_cache
def get_settings() -> Settings:
    return Settings()


def sqlalchemy_url(url: str) -> str:
    """Plain libpq URLs in the environment, the psycopg 3 dialect inside SQLAlchemy."""
    return url.replace("postgresql://", "postgresql+psycopg://", 1)
