# mehmaan

Ordering by QR code for restaurants. Diners scan the code on their table, browse the menu in English or Hindi and send an order. Staff accept it on a tablet, and both sides follow it live until it is served.

Everything here is made up: the restaurant "Imli Lantern", its menu and its accounts.

Status: milestones M0 to M6 of the plan, without the deployment. **Nothing is online, and no restaurant has used it.** Ordering works completely without AI. Guests can ask to cancel an accepted order, and staff decide. Guests who say yes are remembered on their phone, and can delete everything with one button. The owner has reports, groups of guests and message texts, which the app never sends. Tables can be booked on a public page; that is off until the owner turns it on, because guests get no message. With an API key, an assistant helps to choose and fills the cart; the guest still sends the order with a tap. How well it does that with a real model has **not been measured** (`docs/EVALS.md`). Progress and test results are in `docs/reports/`.

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/), Node.js 24 or newer, and Python 3. Everything listens on 127.0.0.1 only.

```bash
make setup    # once: installs, writes .env, creates and fills the database
make dev      # starts everything: http://localhost:3010   (Ctrl+C stops the apps)
make stop     # stops the database container; the data stays
```

**As a diner:** `make links` prints one link per table. Open one, as if you had scanned the code.

**To book a table:** as owner, turn on "Take bookings online" under More, Settings. Then open <http://localhost:3010/book/imli-lantern>. Staff confirm under "Bookings".

**As staff:** open <http://localhost:3010/staff/login>.

| Field | Value |
|---|---|
| Restaurant code | `imli-lantern` |
| Username | `owner` or `staff` |
| Password | `SEED_OWNER_PASSWORD` or `SEED_STAFF_PASSWORD` in your `.env` |

Use two browsers, or one normal and one private window, to see both sides at once. Tap "Start shift" on the staff screen: browsers keep the bell silent until someone touches the page.

## Test it

```bash
make check    # lint, types and every test
make test     # every test: Python, web unit tests, browser tests
make audit    # known vulnerabilities in dependencies
make secrets  # scans the git history (needs gitleaks)
make shots    # only the pictures of every screen, in web/.shots
make demo     # records the demo film, in web/.demo
make load     # a short burst against the whole app, see docs/LOAD.md
make mutations # removes one safeguard at a time and sees if a test notices; hours
```

The tests use a real Postgres with their own databases, and a real browser. They need no API key and do not touch the development data.

## The assistant (optional)

Without a key it is off and its button is hidden. To turn it on, put `ANTHROPIC_API_KEY` in `.env` and start again. Each restaurant can spend at most 1 US dollar per day (`AI_DAILY_CAP_CENTS`).

```bash
make search-model   # 135 MB: lets it find dishes by meaning, on your machine
make eval-search    # measures the search; no key needed
make eval-model     # measures the assistant; needs a key, costs at most 50 cents
```

## Back it up

```bash
make backup
make restore FILE=backups/<file> NAME=<new database>
```

What else to keep, and what to do after a restore: `docs/RUNBOOK.md`.

## If a port is taken

The defaults are 5441 (Postgres), 8010 (API) and 3010 (web). To change them, set `DB_PORT`, `API_PORT` and `WEB_PORT` for the first `make setup`, which writes them to `.env`:

```bash
DB_PORT=5541 API_PORT=8011 WEB_PORT=3011 make setup
```

A second copy on the same machine also needs its own `COMPOSE_PROJECT_NAME`.

## More

`docs/ARCHITECTURE.md` how it fits together, `docs/DECISIONS.md` why, `docs/THREAT_MODEL.md`, `docs/PRIVACY.md`, `docs/RUNBOOK.md`, `docs/DEPLOY.md`, `docs/LOAD.md`, `docs/LICENSES.md`. Coding agents: `AGENTS.md`.
