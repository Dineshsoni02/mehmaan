"""Break one safeguard at a time and see whether a test notices: `make mutations`.

Works on a copy in a temporary folder; the files here are never changed. Not part of the
normal tests, because it takes many minutes. A line that says MISSED is a safeguard that
somebody could remove without any test failing.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent.parent


class Break(NamedTuple):
    group: str
    what: str
    file: str
    old: str
    new: str
    which: int | None = None  # only this occurrence, counted from 0


def filters() -> list[Break]:
    """Every "only this restaurant" in the code, each one made useless."""
    found = []
    for file in sorted((HERE / "src").rglob("*.py")):
        text, seen = file.read_text(), Counter[str]()
        for hit in re.finditer(r"\b([A-Z]\w+\.tenant_id) == [a-z_.]+", text):
            line = text.count("\n", 0, hit.start()) + 1
            name = f"{file.relative_to(HERE / 'src' / 'app')}:{line} {hit[0]}"
            always = f"{hit[1]} == {hit[1]}"
            path = str(file.relative_to(HERE))
            found.append(Break("filters", name, path, hit[0], always, seen[hit[0]]))
            seen[hit[0]] += 1
    return found


A, F, B = "src/app/approvals.py", "src/app/approval_flow.py", "src/app/bookings.py"
R, W = "src/app/routes/bookings.py", "src/app/offers.py"
D, L = "src/app/db.py", "src/app/rls.py"
C, E = "src/app/customers.py", "src/app/erasure.py"
G, K = "src/app/routes/guest.py", "src/app/routes/customers.py"
V5 = "migrations/versions/0005_approvals_and_bookings.py"

BREAKS = [
    Break(
        "approvals",
        "two answers can both count",
        A,
        "            Approval.status == Status.PENDING,\n            Approval.expires_at > now,\n",
        "            Approval.expires_at > now,\n",
    ),
    Break(
        "approvals",
        "a late answer counts",
        A,
        "            Approval.expires_at > now,\n            Approval.args_hash",
        "            Approval.args_hash",
    ),
    Break(
        "approvals",
        "the answer may be about something else",
        A,
        "            Approval.args_hash == args_hash,\n",
        "",
    ),
    Break(
        "approvals",
        "runs again when it is done",
        A,
        "        if row.status == Status.EXECUTED:\n            return None\n        if row.status != Status.APPROVED or",
        "        if",
    ),
    Break(
        "approvals",
        "saved arguments not compared",
        A,
        " or fingerprint(action, args) != row.args_hash",
        "",
    ),
    Break(
        "approvals",
        "no last look at the world",
        A,
        "        if why := await problem(s, row):\n            return why\n        row.status",
        "        row.status",
    ),
    Break(
        "approvals",
        "a no goes the way of a yes",
        F,
        '"recheck" if state["answer"] == "approve" else "tell"',
        '"recheck"',
    ),
    Break("bookings", "times in the past", B, "if starts_at < now + LEAD:", "if False:"),
    Break("bookings", "too far ahead", B, "if starts_at > now + timedelta(days=DAYS_AHEAD):", "if False:"),
    Break(
        "bookings",
        "closed weekdays ignored",
        B,
        "day.isoweekday() not in rules.closed_weekdays\n            and ",
        "",
    ),
    Break("bookings", "may stay past closing", B, "<= rules.closes_min - rules.stay_min", "<= rules.closes_min"),
    Break("bookings", "before opening", B, "rules.opens_min <= since", "0 <= since"),
    Break(
        "bookings",
        "the hour after midnight is not the day before",
        B,
        "        (local.date() - timedelta(days=1), minute + 24 * 60),\n",
        "",
    ),
    Break("bookings", "table size ignored", B, "            DiningTable.seats >= party_size,\n", ""),
    Break("bookings", "closed tables are used", B, "            DiningTable.active,\n", ""),
    Break("bookings", "a large party holds a table", B, "return party_size > rules.max_party", "return False"),
    Break("bookings", "works while switched off", B, "if not tenant.bookings_enabled:", "if False:"),
    Break("bookings", "no limit per number", B, ">= MAX_OPEN_PER_PHONE", ">= 999"),
    Break("bookings", "no lock per restaurant", B, "await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(tenant.id), 0))))", "pass"),
    Break("bookings", "sent twice is two bookings", B, "    if known:\n        return known", "    if False:\n        return known"),
    Break("bookings", "no double-booking rule in the database", V5, 'sa.text("tstzrange(starts_at, ends_at)"), "&&"', 'sa.text("id"), "="'),
    Break("bookings", "a decision can be changed later", B, "            Booking.status.in_(STEPS[status]),\n", ""),
    Break("bookings", "slots ignore what is taken", B, "b[1] < t + rules.stay and b[2] > t", "False"),
    Break("bookings", "a link opens any booking", R, "Booking.tenant_id == token.tenant_id, Booking.token_hash == token.hash", "Booking.tenant_id == token.tenant_id"),
    Break("bookings", "can be cancelled after it began", R, "if booking.starts_at <= datetime.now(UTC):", "if False:"),
    Break("bookings", "staff lists show whole numbers", R, "phone_masked=mask(vault.open(b.phone_sealed))", "phone_masked=vault.open(b.phone_sealed)"),
    Break("bookings", "looking at a number is not written down", R, '    tx.audit("booking.phone_shown", "booking", booking.id)\n', ""),
    Break("bookings", "staff can change the rules", R, "    tx.require_owner()\n", ""),
    Break("bookings", "numbers are stored in plain text", "src/app/private.py", "return self._fernet.encrypt(text.encode())", "return text.encode()"),
    Break("offers", "switched off still works", W, "if not offer.active or not", "if not"),
    Break("offers", "works before it starts", W, "offer.starts_at <= now < offer.ends_at", "now < offer.ends_at"),
    Break("offers", "works after it ended", W, "offer.starts_at <= now < offer.ends_at", "offer.starts_at <= now"),
    Break("offers", "counts every category", W, "if offer.category_id in (None, c)", "if True"),
    Break("offers", "no minimum", W, "if sum(t for _, t in lines) < offer.min_subtotal_paise:", "if False:"),
    Break("offers", "no upper limit", W, "return min(discount, counted, offer.max_discount_paise or discount), None", "return min(discount, counted), None"),
    Break("offers", "more than the dishes cost", W, "return min(discount, counted, offer.max_discount_paise or discount), None", "return min(discount, offer.max_discount_paise or discount), None"),
    Break("offers", "phones see ended offers", W, "            Offer.ends_at > now,\n", ""),
    Break("offers", "phones see offers that are off", W, "            Offer.active,\n", ""),
    Break("offers", "phones see future offers", W, "            Offer.starts_at <= now,\n", ""),
    Break("offers", "staff can make offers", "src/app/routes/offers.py", "    tx.require_owner()\n", ""),
    Break("tenants", "row-level security lets everything through", L, 'check = f"{tenant_column} = {CURRENT_TENANT}"', 'check = "true"'),
    Break("tenants", "the owner role is not bound", L, '        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",\n', ""),
    Break("tenants", "the restaurant stays on the connection", D, "set_config('app.tenant_id', :t, true)", "set_config('app.tenant_id', :t, false)"),
    Break("tenants", "starts as a superuser", D, "if role.rolsuper:", "if False:"),
    Break("tenants", "starts with BYPASSRLS", D, "if role.rolbypassrls:", "if False:"),
    Break("tenants", "starts as the owner of the tables", D, "if owned:", "if False:"),
    Break("tenants", "starts with an unprotected table", D, "if unprotected:", "if False:"),
    Break("tenants", "chat memory not bound to a restaurant", V5, '        op.execute(f"CREATE POLICY own_thread ON {table} USING ({check}) WITH CHECK ({check})")', '        op.execute(f"CREATE POLICY own_thread ON {table} USING (true) WITH CHECK (true)")'),
    Break("tenants", "chat memory keeps the last restaurant", "src/app/ai/memory.py", 'await conn.execute("RESET app.tenant_id")', "pass"),
    Break("customers", "written to without a yes", C, "            Customer.messages,\n", ""),
    Break("customers", "a no on another phone is ignored", C, "            ~said_no,\n", ""),
    Break("customers", "one number twice in the list", C, "        .ext(distinct_on(Customer.phone_hash))\n", ""),
    Break("customers", "the number stays after a no", G, "        guest.phone_sealed = None  # held for messages only\n", "        pass\n"),
    Break("customers", "a number is taken without a yes", G, "if self.phone and not self.messages:", "if False:"),
    Break("customers", "remembered without a yes", G, "    remember: Literal[True]\n", "    remember: bool = True\n"),
    Break("customers", "consent is not written down", G, '        note_consent(tx.db, guest, "remember", granted=True)\n', ""),
    Break("customers", "the list shows whole numbers", K, "phone_masked=mask(vault.open(c.phone_sealed))", "phone_masked=vault.open(c.phone_sealed)"),
    Break("customers", "a download is not written down", K, '    tx.audit("recipients.exported", "draft", draft.id, count=len(rows))\n', ""),
    Break("customers", "a name can be a formula", K, "_cell(name)", "name"),
    Break("customers", "staff download the list", K, '    """The only place where whole numbers leave. Worked out now, not when the draft was\n    written, so a guest who said no in between is not in it."""\n    tx.require_owner()\n', ""),
    Break("customers", "names are stored in plain text", "src/app/private.py", "return self._fernet.encrypt(text.encode())", "return text.encode()"),
    Break("customers", "deleting leaves the assistant's memory", E, "    await forget(db, [c.thread_id for c in chats])\n", ""),
    Break("customers", "deleting leaves the chat", E, "        await db.delete(chat)  # with its messages, events and steps\n", "        pass\n"),
    Break("customers", "deleting leaves the steps of approvals", E, "    await forget(db, [r.thread_id for r in over if r.thread_id])\n", ""),
    Break("customers", "deleting leaves the reason of an approval", E, '        row.reason = ""\n', ""),
    Break("customers", "deleting leaves the text to staff", E, '        .values(message="")\n', "        .values(closed_at=Ticket.closed_at)\n"),
    Break("customers", "deleting leaves stored answers", E, "            IdempotencyKey.actor.in_([f\"diner:{i}\" for i in sessions]),\n", "            IdempotencyKey.actor.in_([]),\n"),
    Break("customers", "deleting leaves bookings", E, "Booking.id.in_(who.bookings)", "Booking.id.in_([])"),
    Break("customers", "deleting leaves no line with IDs", E, '            "erased": {', '            "other": {'),
    Break("customers", "nobody is forgotten after a year", "src/app/worker.py", "            await erase(s, tenant_id, Who(customers=ids))\n", "            pass\n"),
    Break("customers", "the assistant's own price in a draft", "src/app/drafts.py", "        or own_amount(rest)\n", ""),
    Break("customers", "a number in a draft", "src/app/drafts.py", '        or re.search(r"\\d", rest)\n', ""),
]  # fmt: skip

TESTS = {
    "approvals": ["tests/test_approvals.py"],
    "bookings": ["tests/test_bookings.py"],
    "offers": ["tests/test_offers.py", "tests/test_management.py"],
    # SEC_05 looks at the files of the repository, which the copy is not.
    "tenants": [
        "tests/test_tenancy.py",
        "tests/test_security.py",
        "-k",
        "not SEC_05",
        "tests/test_assistant.py",
    ],
    "filters": [],  # see `tests_for`
    "customers": ["tests/test_customers.py", "tests/test_erasure.py"],
}


def tests_for(b: Break) -> list[str]:
    """For a filter the tests of its own file. They all fail on a statement that names no
    restaurant, see conftest.py."""
    if b.group != "filters":
        return TESTS[b.group]
    path = Path(b.file)
    chat = [
        "tests/test_assistant.py",
        "tests/test_assistant_limits.py",
        "tests/test_search.py",
        "tests/test_approvals.py",
    ]
    own = {
        "ai": chat,
        "approvals": TESTS["approvals"],
        "requests": TESTS["approvals"],
        "bookings": TESTS["bookings"],
        "offers": TESTS["offers"],
        "chat": chat,
        "customers": TESTS["customers"],
        "guest": TESTS["customers"],
        "erasure": TESTS["customers"],
        "restore": TESTS["customers"],
        "reports": ["tests/test_reports.py"],
        "worker": ["tests/test_orders.py", "tests/test_erasure.py"],
    }
    key = "ai" if path.parent.name == "ai" else path.stem
    mine = own.get(key, ["tests/test_orders.py", "tests/test_live.py", "tests/test_management.py"])
    return [*mine, "tests/test_tenancy.py", "-k", "not SEC_05 and not start"]


def noticed(source: Path, broken: Break | None, tests: list[str]) -> str | None:
    """The first test that fails, or None."""
    with tempfile.TemporaryDirectory(prefix="mehmaan-mutate-") as folder:
        copy = Path(folder) / "backend"
        shutil.copytree(source, copy)
        if broken:
            file = copy / broken.file
            text = file.read_text()
            if broken.old not in text:
                raise SystemExit(f"not found any more: {broken.group}: {broken.what}")
            if broken.which is None:
                file.write_text(text.replace(broken.old, broken.new))
            else:
                parts = text.split(broken.old)
                n = broken.which + 1
                before, after = broken.old.join(parts[:n]), broken.old.join(parts[n:])
                file.write_text(before + broken.new + after)
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-p", "no:cacheprovider", *tests],
            cwd=copy,
            env={
                **os.environ,
                "PYTHONPATH": str(copy / "src"),
                "MEHMAAN_TEST_DB": "mehmaan_test_mut",
            },
            capture_output=True,
            text=True,
            check=False,
        )
    if done.returncode == 0:
        return None
    lines = [x for x in done.stdout.splitlines() if x.startswith(("FAILED tests", "ERROR tests"))]
    return lines[0].split(" - ")[0].split("::")[-1] if lines else "the tests could not run"


def main() -> None:
    # "filters" is a group; "filters:ai/" only those with "ai/" in the name.
    chosen = [arg.partition(":") for arg in sys.argv[1:] or TESTS]
    breaks = [
        b
        for b in [*BREAKS, *filters()]
        if any(b.group == group and part in b.what for group, _, part in chosen)
    ]
    folder = tempfile.TemporaryDirectory(prefix="mehmaan-mutate-")
    # One copy at the start, so that work on the files here can go on meanwhile.
    source = Path(folder.name) / "source"
    ignored = shutil.ignore_patterns(".venv", "__pycache__", ".*_cache")
    shutil.copytree(HERE, source, ignore=ignored)
    used = {t for b in breaks for t in tests_for(b) if t.startswith("tests/")}
    if first := noticed(source, None, [*sorted(used), "-k", "not SEC_05"]):
        raise SystemExit(f"{first} fails without any change, so this proves nothing")
    missed = 0
    for b in breaks:
        by = noticed(source, b, tests_for(b))
        missed += by is None
        print(
            f"{'noticed' if by else 'MISSED '}  {b.group}: {b.what}" + (f"  ({by})" if by else "")
        )
        sys.stdout.flush()
    print(f"{len(breaks) - missed} of {len(breaks)} noticed")
    raise SystemExit(1 if missed else 0)


if __name__ == "__main__":
    main()
