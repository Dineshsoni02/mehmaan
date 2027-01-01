# Deployment

**Nothing is deployed, and none of this has been tried.** Hosting, a domain and its cost are the owner's decision. These are the steps and the open questions, so that it takes an afternoon once that is decided.

## What runs

| Part | Command | Needs |
|---|---|---|
| Database | Postgres 17 with `vector`, `pg_trgm`, `btree_gist` | Two extra roles without superuser rights |
| API | `cd backend && uv sync --locked --no-dev && uv run python -m app.server` | One process. Rate limits are counted inside it, so a second one needs a shared counter first (decision 6) |
| Worker | `cd backend && uv run python -m app.worker` | Always on. It closes unanswered orders each second, so a host that puts idle processes to sleep does not fit |
| Web | `cd web && npm ci && npx next build && npx next start` | Node 24 |

## Where

Looked up on 2 January 2027; check again before paying. None of them has been tried.

| Choice | For | Against |
|---|---|---|
| **One small virtual server** with all four parts behind a proxy that handles HTTPS | Streams are not cut, the database's superuser is ours, backups work as in the runbook | Updates and backups are our own work |
| Render | Managed. The smallest paid web service and worker are listed at 7 US dollars a month each, Postgres from 6 ([prices](https://render.com/pricing)) | Three services and a database. The free ones sleep after 15 minutes, and a free database ends after 30 days ([limits](https://render.com/docs/free)), so they do not fit |
| Fly.io | Machines from 3.69 US dollars a month for 512 MB, managed Postgres from 4 ([prices](https://docs.fly.io/about/pricing)) | More to learn. Price in India was not listed there |
| Railway | Pays by use: 10 US dollars per GB of memory and 20 per processor a month, 5 dollars minimum ([prices](https://docs.railway.com/reference/pricing/plans)) | The bill is hard to foresee |

**The web app on Netlify, as the shared standards want, does not fit well.** The live streams pass through the web app and should stay open for hours. Netlify ends a streaming function after 60 seconds ([limits](https://docs.netlify.com/build/functions/api/)) and a passed-on request after 26 ([rewrites](https://docs.netlify.com/manage/routing/redirects/rewrites-proxies/)). Screens would reconnect by themselves and lose nothing, but every tablet would do so once or twice a minute, all evening. Proposal: run the web app beside the API.

## Steps

1. Create the database. Run `python -m app.cli bootstrap` with its administrator, or create the roles `mehmaan_owner` and `mehmaan_app` by hand. **The app's role must not be a superuser, own tables or have `BYPASSRLS`.** The API refuses to start otherwise.
2. Set the values below as secrets of the host, never in a file in the repository.
3. `OWNER_DATABASE_URL=... uv run alembic upgrade head`.
4. Start API and worker. `/readyz` and `/workerz` must both answer 200. Let something watch both.
5. Build and start the web app. Open it over HTTPS.
6. Create the restaurant and its accounts. There is only the demo menu so far: a real restaurant has to be entered by its owner, and no command creates an empty one yet.
7. Turn on daily backups and copy them to another place. **Restore one before the first guest.** `scripts/backup.sh` uses the database container; a hosted database needs `pg_dump --format=custom` of the same version with a role that may pass row-level security, or the host's own backups.
8. Keep the logs at least as long as the backups (see `RUNBOOK.md`).
9. Order something from a real phone over mobile data, and let the tablet sleep and wake.

| Value | Note |
|---|---|
| `DATABASE_URL`, `OWNER_DATABASE_URL` | The second only for migrations |
| `DATA_KEY`, `TABLE_TOKEN_KEY` | New ones, not those of a development machine. Keep a copy in a password manager |
| `WEB_ORIGIN` | The public address. It is printed in the table codes, so choose the domain before printing |
| `COOKIE_SECURE=true` | |
| `API_INTERNAL_URL` | How the web app reaches the API |
| `TRUSTED_PROXIES`, `CLIENT_IP_HEADER` | The addresses of the host's proxy and of the web app. Without them all visitors count as one |
| `RETAIN_RECORDS_DAYS`, `RETAIN_CUSTOMERS_DAYS` | The owner's decision, see `PRIVACY.md` |
| `ANTHROPIC_API_KEY` | Optional. Without it the assistant is off |

Any proxy in front must pass `text/event-stream` on at once and keep quiet connections open for at least 15 seconds; a beat comes every 5.

Memory: about 200 MB for the API, about 700 MB with the search model.

## Going back

Code: start the previous version. Database: `alembic downgrade -1` deletes what the last migration added (see the runbook), so take a backup first, and prefer a fix.
