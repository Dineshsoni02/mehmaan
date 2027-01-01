# Runbook

Nothing is deployed yet. These steps are for a local or single-server setup.

| Problem | What to do |
|---|---|
| Is it healthy? | `curl localhost:8010/readyz` fails only when the database is down. `curl localhost:8010/workerz` fails when the worker is down: watch both |
| Board shows "No connection" | Check `/readyz`, then the Wi-Fi. Orders that diners were told are "sent" are stored, and appear when it is back |
| Orders do not time out | The worker is down. Start it: `cd backend && uv run --env-file ../.env python -m app.worker` |
| Turn the assistant off | One restaurant: Settings, as owner; works at once. All: `AI_ENABLED=false` and restart the API |
| Assistant says it is unavailable | Settings shows today's spending against the cap (`AI_DAILY_CAP_CENTS`, per restaurant and UTC day). Otherwise look for `app.ai` in the logs |
| A table code is misused | Staff, Tables, QR code, "Make a new code". Print it again |
| New member of staff | `cd backend && uv run --env-file ../.env python -m app.cli create-staff --help` |
| Undo the last migration | `cd backend && uv run --env-file ../.env alembic downgrade -1`. Undoing 0004 deletes chats, offers and requests; undoing 0003 deletes all orders |
| Start again with demo data | `make reset-db` deletes this project's database |
| Find a request | Every answer has `X-Request-ID`. Search the JSON logs for it |

Backups and restoring them (X-OPS-03) are part of M6.
