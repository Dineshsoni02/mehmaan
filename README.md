# mehmaan

Ordering by QR code for restaurants. Diners scan the code on their table, browse the menu in English or Hindi and send an order. Staff accept it on a tablet, and both sides follow it live until it is served.

| The guest's menu | The guest's order | The staff tablet |
|---|---|---|
| <img src="docs/images/menu.png" alt="Menu on a phone, with filters and dishes" width="200"> | <img src="docs/images/order.png" alt="An order on a phone, being cooked" width="200"> | <img src="docs/images/board.png" alt="Board with two new orders and one in the kitchen" width="420"> |

The restaurant "Imli Lantern", its menu and its guests are made up.

## What it is not, yet

- **Never used in a real restaurant**, and not online anywhere.
- **The AI assistant had only a few real questions.** It answered them on Gemini, but all its tests use a scripted stand-in, so its quality is NOT MEASURED (`docs/EVALS.md`). Without an API key it is off, and everything else works.
- The dish photos are examples from Wikimedia Commons (`docs/PHOTOS.md`). Staff cannot upload their own yet.
- No payments, and the app sends no messages. So online bookings are off until the owner turns them on: guests must look at their booking page for the answer.
- The Hindi texts were written by AI and need a native reader. The app was not tried on real phones or in Safari.
- There is no screen for adding a restaurant; only the demo data creates one.

## What it does

- **Guests** order in rounds, follow each order live, and can ask to cancel one that was accepted. Staff decide.
- **Staff** have a live board with a bell, which catches up by itself after a lost connection.
- **Guests who say yes** are remembered on their phone, and can delete everything with one button.
- **Owners** edit the menu, offers and limits, and see reports and groups of guests. Message texts are drafted to copy, never sent.
- **The assistant** helps to choose and fills the cart. The guest still sends the order with a tap, and staff approve anything that gives something away.

Progress and test results are in `docs/reports/`.

## Run it

It runs on macOS or Linux. On Windows only through WSL2, which was **not tested**: clone it into the home folder of the Linux system, not under `/mnt/c`.

You need Docker, [uv](https://docs.astral.sh/uv/), Node.js 24 or newer, and Python 3. Everything listens on 127.0.0.1 only.

```bash
make setup        # once: installs, writes .env, creates and fills the database
make prototype    # the whole app with sample data, also for phones on the same Wi-Fi
```

Open <http://localhost:3010>. The start page opens the menu of a table as a guest, shows a code to scan with a real phone, and signs you in as the owner or as staff with the details filled in. `Ctrl+C` stops it.

While `make prototype` runs, everyone on the same Wi-Fi can open the demo and its made-up accounts. Use `make dev` to keep it on this computer.

```bash
make dev          # for working on the code: reloads by itself, this computer only
make stop         # stops the database container; the data stays
make links        # one link per table
make show-login   # the demo sign-in
```

The start page exists only with `DEMO_MODE`, which these two commands turn on. The app refuses to start with it on a public address.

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

Without a key it is off and its button is hidden. It works with a key from Google Gemini or Anthropic. There are two ways to add one:

- **On the start page:** open <http://localhost:3010> on the computer itself and click "Add an API key". The key is checked, stored encrypted in `.demo-key` (not in git) and never shown again. It works at once.
- **In `.env`:** set `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` and start again.

Each restaurant can spend at most 1 US dollar per day (`AI_DAILY_CAP_CENTS`), at the prices in `config.py`. With a free Gemini key Google may use the chats to improve its products, so use it for the demo only. When a Gemini model is overloaded, a smaller one takes over for five minutes. How well either model answers has not been measured.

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

`docs/ARCHITECTURE.md` how it fits together, `docs/DECISIONS.md` why, `docs/THREAT_MODEL.md`, `docs/PRIVACY.md`, `docs/RUNBOOK.md`, `docs/DEPLOY.md`, `docs/LOAD.md`, `docs/LICENSES.md`, `docs/PHOTOS.md`. To change the code: `CONTRIBUTING.md`.
