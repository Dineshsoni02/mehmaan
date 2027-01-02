"""Settings. Read from environment variables only; nothing here opens a file."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.private import Vault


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

    # Shows a start page with table links and the sign-in of the demo accounts, to everybody.
    # Only for a made-up restaurant on this computer or this Wi-Fi: see `_demo_stays_here`.
    demo_mode: bool = False
    demo_restaurant: str = "imli-lantern"
    seed_owner_password: SecretStr | None = None
    seed_staff_password: SecretStr | None = None
    # Keeps the API key that was typed on the start page, encrypted. Empty: until the restart.
    demo_key_file: str = ""

    # Addresses or networks (comma separated) of our own proxies. Only a request that
    # comes straight from one of them may say who the client is, in `client_ip_header`.
    # Empty: the header is ignored and the address of the connection counts.
    trusted_proxies: str = ""
    client_ip_header: str = "x-forwarded-for"

    # Days until old rows are deleted; 0 keeps them. Table visits with their orders, and the
    # audit log, may be business records, so nothing removes them unless the owner decides to.
    retain_records_days: int = Field(default=0, ge=0, le=3650)

    # Chats, with everything the assistant remembers of them, are deleted after this many
    # days. A chat may hold something personal, so there is no "for ever".
    retain_chat_days: int = Field(default=30, ge=1, le=365)

    # Encrypts names and phone numbers of bookings. Losing it makes them unreadable.
    data_key: SecretStr
    # Bookings, with name and number, are deleted this many days after the visit.
    retain_bookings_days: int = Field(default=90, ge=1, le=365)

    # Guests who asked to be remembered are forgotten this many days after their last visit.
    retain_customers_days: int = Field(default=365, ge=30, le=1095)

    # --- Assistant. Without a key it is off and everything else works. ---
    # One of the two is enough. With both, Anthropic's is used.
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    ai_enabled: bool = True  # the operator's kill switch, for every restaurant
    ai_agent_model: str = "claude-sonnet-5-6"
    ai_router_model: str = "claude-haiku-5-5"
    gemini_agent_model: str = "gemini-3.8-flash"
    gemini_router_model: str = "gemini-3.5-flash-lite"
    # While one of them is overloaded: the agent uses the router's model, the router this one.
    gemini_spare_model: str = "gemini-3.1-flash-lite"
    # US dollars per million tokens: input, output. Used for the cap, so it must be right;
    # a model that is not listed here is refused at the start. Checked 2026-12-10, and
    # Gemini 2027-01-02. Its free tier is counted as if it were paid.
    ai_prices: dict[str, tuple[Decimal, Decimal]] = {
        "claude-sonnet-5-6": (Decimal("2.00"), Decimal("10.00")),
        "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
        "gemini-3.8-flash": (Decimal("1.50"), Decimal("7.50")),
        "gemini-3.5-flash-lite": (Decimal("0.30"), Decimal("2.50")),
        "gemini-3.1-flash-lite": (Decimal("0.25"), Decimal("1.50")),
    }
    ai_daily_cap_cents: int = Field(default=100, ge=0)  # per restaurant and UTC day
    ai_call_timeout_s: float = Field(default=20, gt=0)
    ai_turn_timeout_s: float = Field(default=60, gt=0)
    ai_max_output_tokens: int = Field(default=4000, ge=256)  # includes the model's thinking
    ai_max_steps: int = Field(default=6, ge=1, le=20)  # model calls of one skill in one turn
    # Up to this many dishes the whole menu goes into the prompt. See docs/EVALS.md.
    ai_menu_in_prompt_max: int = Field(default=60, ge=0)
    # Folder with the search model (`make search-model`). Empty or missing: keywords only.
    search_model_dir: str = ""
    rate_chat_session_per_min: int = Field(default=10, ge=1)
    rate_chat_ip_per_min: int = Field(default=60, ge=1)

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
    rate_booking_ip_per_min: int = Field(default=6, ge=1)
    rate_booking_read_ip_per_min: int = Field(default=120, ge=1)

    @field_validator("anthropic_api_key", "gemini_api_key")
    @classmethod
    def _empty_is_none(cls, value: SecretStr | None) -> SecretStr | None:
        return value if value and value.get_secret_value().strip() else None

    @model_validator(mode="after")
    def _prices_known(self) -> Settings:
        used = {self.ai_agent_model, self.ai_router_model}
        used |= {self.gemini_agent_model, self.gemini_router_model, self.gemini_spare_model}
        if missing := used - set(self.ai_prices):
            raise ValueError(f"no price for {sorted(missing)}, so the spending cap cannot work")
        return self

    @model_validator(mode="after")
    def _demo_stays_here(self) -> Settings:
        """The demo shows passwords, so it must be impossible to put it online by mistake."""
        if self.demo_mode and not _is_local(urlsplit(self.web_origin).hostname or ""):
            raise ValueError("DEMO_MODE shows passwords and is refused on a public address")
        return self

    @property
    def origins(self) -> frozenset[str]:
        """Addresses whose pages may change something. In the demo also this computer's own
        names, so that the laptop can use localhost while phones use the Wi-Fi address."""
        if not self.demo_mode:
            return frozenset({self.web_origin})
        port = urlsplit(self.web_origin).port
        end = f":{port}" if port else ""
        here = {f"http://localhost{end}", f"http://127.0.0.1{end}"}
        return frozenset({self.web_origin} | here)

    @property
    def proxies(self) -> tuple[IPv4Network | IPv6Network, ...]:
        return tuple(ip_network(p.strip()) for p in self.trusted_proxies.split(",") if p.strip())

    @field_validator("data_key")
    @classmethod
    def _usable_keys(cls, value: SecretStr) -> SecretStr:
        Vault(value.get_secret_value())  # raises ValueError if it is not a key
        return value

    @field_validator("trusted_proxies")
    @classmethod
    def _networks(cls, value: str) -> str:
        for part in filter(None, (p.strip() for p in value.split(","))):
            ip_network(part)  # raises ValueError, so a typing mistake stops the start
        return value

    @field_validator("retain_records_days")
    @classmethod
    def _not_by_accident(cls, value: int) -> int:
        if 0 < value < 30:
            raise ValueError("use 0 to keep records, or at least 30 days")
        return value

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


def _is_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        address = ip_address(host)
    except ValueError:
        return False  # a name can point anywhere
    return address.is_loopback or address.is_private


@lru_cache
def get_settings() -> Settings:
    return Settings()


def sqlalchemy_url(url: str) -> str:
    """Plain libpq URLs in the environment, the psycopg 3 dialect inside SQLAlchemy."""
    return url.replace("postgresql://", "postgresql+psycopg://", 1)
