"""The start page of the local demo shows passwords. So: off by default, and never public."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings
from conftest import serve
from restaurant import ORIGIN, PASSWORD, Restaurant


def demo_settings(settings: Settings, rest: Restaurant, **changes: Any) -> Settings:
    return settings.model_copy(
        update={
            "demo_mode": True,
            "demo_restaurant": rest.slug,
            "web_origin": "http://192.168.1.20:3010",
            "seed_owner_password": SecretStr(PASSWORD),
            "seed_staff_password": SecretStr(PASSWORD),
            **changes,
        }
    )


async def test_without_demo_mode_there_is_no_start_page(rest: Restaurant) -> None:
    client = rest.browser()
    assert (await client.get("/api/demo")).status_code == 404
    assert (await client.get("/api/demo/qr.svg", params={"table": "4"})).status_code == 404


@pytest.mark.parametrize(
    ("origin", "fine"),
    [
        ("http://localhost:3010", True),
        ("http://127.0.0.1:3010", True),
        ("http://192.168.1.20:3010", True),
        ("http://10.0.0.7", True),
        ("https://mehmaan.example", False),
        ("http://8.8.8.8:3010", False),
        ("http://localhost.evil.example", False),
    ],
)
def test_demo_mode_is_refused_on_a_public_address(
    settings: Settings, origin: str, fine: bool
) -> None:
    values: dict[str, Any] = settings.model_dump() | {"web_origin": origin, "demo_mode": True}
    if fine:
        assert Settings(**values).demo_mode
    else:
        with pytest.raises(ValidationError, match="refused on a public address"):
            Settings(**values)


async def test_the_start_page_opens_both_sides(rest: Restaurant, settings: Settings) -> None:
    async with serve(demo_settings(settings, rest)) as url:
        rest.base_url = url
        client = rest.browser()
        found = (await client.get("/api/demo")).json()
        assert found["slug"] == rest.slug
        assert found["phones"] is True
        assert len(found["tables"]) == len(rest.tables)

        here = {"Origin": "http://192.168.1.20:3010"}
        token = found["tables"][0]["path"].removeprefix("/t/")
        scan = await client.post("/api/diner/session", json={"token": token}, headers=here)
        assert scan.status_code == 200
        for account in found["accounts"]:
            body = {"restaurant": found["slug"]} | {k: account[k] for k in ("username", "password")}
            answer = await client.post("/api/staff/login", json=body, headers=here)
            assert answer.json()["role"] == account["role"]

        code = await client.get("/api/demo/qr.svg", params={"table": found["tables"][0]["label"]})
        assert code.headers["content-type"] == "image/svg+xml"
        missing = await client.get("/api/demo/qr.svg", params={"table": "no such table"})
        assert missing.status_code == 404


async def test_the_demo_opens_this_computer_and_nobody_else(
    rest: Restaurant, settings: Settings
) -> None:
    async with serve(demo_settings(settings, rest)) as url:
        rest.base_url = url
        client = rest.browser()
        for origin, status in (
            ("http://192.168.1.20:3010", 200),
            ("http://localhost:3010", 200),
            ("http://127.0.0.1:3010", 200),
            ("http://localhost:9999", 403),
            ("http://192.168.1.21:3010", 403),
            (ORIGIN, 403),
        ):
            answer = await client.post(
                "/api/diner/session", json={"token": rest.token("1")}, headers={"Origin": origin}
            )
            assert answer.status_code == status, origin


def test_without_the_demo_only_the_one_address_counts(settings: Settings) -> None:
    assert settings.origins == {ORIGIN}
