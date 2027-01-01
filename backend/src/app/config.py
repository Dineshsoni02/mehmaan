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
