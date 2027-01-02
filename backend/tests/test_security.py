from __future__ import annotations

import io
import itertools
import json
import logging
import os
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import redirect_stdout
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.logs import JsonFormatter
from app.security import TableToken
from conftest import free_port, serve, until_up
from restaurant import ORIGIN, PASSWORD, Restaurant
from test_tenancy import NO_SESSION_NEEDED, api_routes, sample_ids

MakeRestaurant = Callable[[], Awaitable[Restaurant]]


async def test_X_SEC_01_no_session_expired_session_and_tampered_cookie(
    rest: Restaurant, settings: Settings
) -> None:
    async def expect_401(cookies: dict[str, str]) -> None:
        client = rest.browser()
        client.cookies.update(cookies)
        for method, path in api_routes(settings):
            if (method, path) in NO_SESSION_NEEDED:
                continue
            url = path
            for name, value in sample_ids(rest).items():
                url = url.replace(f"{{{name}}}", str(value))
            response = await client.request(method, url)
            assert response.status_code == 401, (method, path, response.text)
            assert set(response.json()) == {"code", "message"}

    await expect_401({})
    staff, diner = await rest.staff("owner"), await rest.diner()
    good = {"mh_staff": staff.cookies["mh_staff"], "mh_diner": diner.cookies["mh_diner"]}
    # Another secret; another tenant; nonsense; the two cookies swapped.
    await expect_401(
        {k: v[:-4] + ("AAAA" if v[-4:] != "AAAA" else "BBBB") for k, v in good.items()}
    )
    await expect_401({k: uuid.uuid4().hex + v[32:] for k, v in good.items()})
    await expect_401(dict.fromkeys(good, "x" * 500))
    await expect_401({"mh_staff": good["mh_diner"], "mh_diner": good["mh_staff"]})
    rest.sql("UPDATE staff_sessions SET expires_at = now() - interval '1 second'")
    rest.sql("UPDATE diner_sessions SET expires_at = now() - interval '1 second'")
    await expect_401(good)


async def test_X_SEC_01_logout_and_deactivation_end_the_session(rest: Restaurant) -> None:
    staff = await rest.staff()
    cookie = staff.cookies["mh_staff"]
    assert (await staff.post("/api/staff/logout")).status_code == 200
    staff.cookies.set("mh_staff", cookie)
    assert (await staff.get("/api/staff/me")).status_code == 401

    other = await rest.staff("staff2")
    rest.sql("UPDATE staff_users SET active = false WHERE username = 'staff2'")
    assert (await other.get("/api/staff/me")).status_code == 401


async def test_staff_login_failures_look_the_same_and_cookies_are_protected(
    rest: Restaurant,
) -> None:
    client = rest.browser()
    answers = []
    for restaurant, username, password in (
        (rest.slug, "staff", "wrong password"),
        (rest.slug, "nobody", PASSWORD),
        ("no-such-place", "staff", PASSWORD),
    ):
        r = await client.post(
            "/api/staff/login",
            json={"restaurant": restaurant, "username": username, "password": password},
        )
        answers.append((r.status_code, r.json()))
    assert answers[0][0] == 401
    assert answers[0] == answers[1] == answers[2]

    r = await client.post(
        "/api/staff/login",
        json={"restaurant": rest.slug, "username": "staff", "password": PASSWORD},
    )
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert rest.sql("SELECT action FROM audit_log") == [("staff.login",)]


async def test_the_restaurant_can_be_typed_as_a_name(rest: Restaurant, settings: Settings) -> None:
    """ "Imli Lantern" means imli-lantern, and other spellings give no extra guesses."""
    async with serve(settings.model_copy(update={"rate_login_user_per_min": 3})) as url:
        rest.base_url = url
        client = rest.browser()
        typed = f" {rest.slug.upper().replace('-', '  ')} "
        codes = []
        for restaurant, password in (
            (typed, PASSWORD),
            (rest.slug, "x"),
            (typed, "x"),
            (typed, "x"),
        ):
            body = {"restaurant": restaurant, "username": "owner", "password": password}
            codes.append((await client.post("/api/staff/login", json=body)).status_code)
        assert codes == [200, 401, 401, 429]


async def test_cookies_are_secure_unless_turned_off(rest: Restaurant, settings: Settings) -> None:
    async with serve(settings.model_copy(update={"cookie_secure": True})) as url:
        rest.base_url = url
        response = await rest.browser().post("/api/diner/session", json={"token": rest.token("1")})
    assert "; secure" in response.headers["set-cookie"].lower()


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": ORIGIN},
        {"X-Requested-With": "mehmaan"},
        {"Origin": "https://evil.example", "X-Requested-With": "mehmaan"},
        {"Origin": "null", "X-Requested-With": "mehmaan"},
        {"Origin": ORIGIN + ".evil.example", "X-Requested-With": "mehmaan"},
    ],
)
async def test_X_SEC_02_changing_requests_need_our_origin_and_header(
    rest: Restaurant, settings: Settings, headers: dict[str, str]
) -> None:
    staff = await rest.staff("owner")
    async with httpx.AsyncClient(base_url=rest.base_url, cookies=staff.cookies) as raw:
        for method, path in api_routes(settings):
            if method == "GET":
                continue
            url = path
            for name, value in sample_ids(rest).items():
                url = url.replace(f"{{{name}}}", str(value))
            response = await raw.request(
                method, url, headers={**headers, "Idempotency-Key": uuid.uuid4().hex}, json={}
            )
            assert response.status_code == 403, (method, path)
            assert response.json()["code"] == "cross_site"


async def test_X_SEC_03_limits_per_session_and_per_address(
    rest: Restaurant, settings: Settings
) -> None:
    low = settings.model_copy(
        update={
            "rate_session_per_min": 5,
            "rate_ip_per_min": 40,
            "trusted_proxies": "127.0.0.1, 10.0.0.0/8",
        }
    )
    async with serve(low) as url:
        rest.base_url = url
        one, two = await rest.diner("1"), await rest.diner("2")
        codes = [(await one.get("/api/diner/session")).status_code for _ in range(8)]
        assert codes == [200] * 5 + [429] * 3
        limited = await one.get("/api/diner/session")
        assert int(limited.headers["retry-after"]) >= 1
        # Another phone on the same Wi-Fi is not affected by the first one.
        assert (await two.get("/api/diner/session")).status_code == 200

        # A flood with a new fake cookie each time still meets the address limit.
        # The client writes the start of the header; our proxies write the end.
        fake_start = itertools.count(1)

        async def hit(address: str) -> int:
            fake = {"Cookie": f"mh_diner={uuid.uuid4().hex}.{uuid.uuid4().hex}"}
            r = await rest.browser().get(
                "/api/diner/session",
                headers={
                    "X-Forwarded-For": f"198.51.100.{next(fake_start)}, {address}, 10.1.1.1",
                    **fake,
                },
            )
            return r.status_code

        codes = [await hit("203.0.113.5") for _ in range(45)]
        assert codes[:40] == [401] * 40
        assert 429 in codes[40:]
        assert await hit("203.0.113.6") == 401


async def test_X_SEC_03_a_made_up_client_address_changes_nothing(
    rest: Restaurant, settings: Settings
) -> None:
    """The default trusts no proxy. Run through the real start command, because the web
    server has a header rule of its own that must be off."""
    port = free_port()
    env = {
        **os.environ,
        "DATABASE_URL": settings.database_url.get_secret_value(),
        "TABLE_TOKEN_KEY": settings.table_token_key.get_secret_value(),
        "DATA_KEY": settings.data_key.get_secret_value(),
        "WEB_ORIGIN": settings.web_origin,
        "RATE_IP_PER_MIN": "20",
        "TRUSTED_PROXIES": "",
        "API_PORT": str(port),
    }
    process = subprocess.Popen(  # noqa: ASYNC220 - returns at once
        [sys.executable, "-m", "app.server"], env=env
    )
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            await until_up(client)
            codes = [
                (
                    await client.get(
                        "/api/diner/session", headers={"X-Forwarded-For": f"203.0.113.{i}"}
                    )
                ).status_code
                for i in range(30)
            ]
    finally:
        process.terminate()
        process.wait(timeout=10)
    assert codes[:20] == [401] * 20
    assert 429 in codes[20:], "a new fake address each time must not reset the limit"


async def test_X_SEC_03_login_attempts_are_limited(rest: Restaurant, settings: Settings) -> None:
    async with serve(settings.model_copy(update={"rate_login_user_per_min": 3})) as url:
        rest.base_url = url
        client = rest.browser()
        body = {"restaurant": rest.slug, "username": "owner", "password": "guess"}
        codes = [(await client.post("/api/staff/login", json=body)).status_code for _ in range(5)]
        assert codes == [401, 401, 401, 429, 429]


async def test_X_SEC_05_logs_hold_no_cookies_tokens_passwords_or_names(
    rest: Restaurant, settings: Settings
) -> None:
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # the test client, not the app
    try:
        with redirect_stdout(io.StringIO()):
            staff = await rest.staff("owner")
            diner = await rest.diner()
            await staff.get("/api/staff/tables")
            await staff.post("/api/staff/login", json={"restaurant": "x", "username": "y"})
            await diner.get("/api/diner/menu?phone=9876543210")
            await rest.browser().get("/api/nothing/9876543210/someone@example.com")
    finally:
        logging.getLogger().removeHandler(handler)
    text = out.getvalue()
    lines = [json.loads(line) for line in text.splitlines()]
    assert any(x.get("route") == "/api/diner/menu" and x["status"] == 200 for x in lines)
    assert any(x.get("tenant_id") == str(rest.tenant_id) for x in lines)
    for secret in (
        PASSWORD,
        staff.cookies["mh_staff"],
        diner.cookies["mh_diner"],
        rest.token("4"),
        "9876543210",
    ):
        assert secret not in text
    assert not re.search(r"[\w.]+@[\w.]+\.\w+", text)


def test_X_SEC_05_no_secret_files_are_tracked() -> None:
    """Gitleaks scans the contents (pre-commit hook and CI). This guards the obvious slip."""
    root = Path(__file__).resolve().parents[2]
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split()
    assert "backend/src/app/main.py" in tracked
    env_files = [f for f in tracked if Path(f).name.startswith(".env")]
    assert env_files == [".env.example"]
    example = (root / ".env.example").read_text().splitlines()
    assert all(line.startswith("#") or line.endswith("=") for line in example if line)


# --- Table codes -----------------------------------------------------------


async def test_M_TBL_01_tampered_expired_and_rotated_codes_are_refused(
    rest: Restaurant, settings: Settings
) -> None:
    client = rest.browser()

    async def scan(token: str) -> int:
        client.cookies.clear()
        return (await client.post("/api/diner/session", json={"token": token})).status_code

    good = rest.token("4")
    assert await scan(good) == 200
    # Change each character in turn: every one of them matters. The last one carries
    # spare bits, and must still not open anything different.
    for i in range(0, len(good) - 1, 7):
        swapped = good[:i] + ("A" if good[i] != "A" else "B") + good[i + 1 :]
        assert await scan(swapped) == 403, i
    for bad in ("x", good[:-5], good + "AAAA", "é" * 10, good.replace(good[:4], "....")):
        assert await scan(bad) == 403, bad
    other_key = TableToken(rest.tenant_id, rest.tables["4"], 1).sign("k" * 40)
    assert await scan(other_key) == 403
    assert await scan(rest.token("4", expires_at=int(time.time()) - 1)) == 403
    assert await scan(rest.token("4", expires_at=int(time.time()) + 60)) == 200

    diner = await rest.diner("4")
    neighbour = await rest.diner("5")
    staff = await rest.staff()
    rotated = await staff.post(f"/api/staff/tables/{rest.tables['4']}/rotate")
    assert rotated.json()["code_version"] == 2
    assert await scan(good) == 403
    assert (await diner.get("/api/diner/session")).status_code == 401, "old phones are out too"
    assert (await neighbour.get("/api/diner/session")).status_code == 200
    assert await scan(rotated.json()["link"].rsplit("/", 1)[1]) == 200


async def test_scanning_again_keeps_the_visit_and_two_phones_share_the_table(
    rest: Restaurant,
) -> None:
    diner = await rest.diner("4")
    cookie = diner.cookies["mh_diner"]
    await diner.post("/api/diner/session", json={"token": rest.token("4")})
    assert diner.cookies["mh_diner"] == cookie
    await rest.diner("4")
    assert rest.sql("SELECT count(*) FROM table_sessions") == [(1,)]
    assert rest.sql("SELECT count(*) FROM diner_sessions") == [(2,)]
    await diner.post("/api/diner/session", json={"token": rest.token("5")})
    assert (await diner.get("/api/diner/session")).json()["table"] == "5"
