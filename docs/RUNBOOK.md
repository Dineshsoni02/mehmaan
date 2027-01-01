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
| Staff approved but nothing happened | It is done within seconds, also after a restart. If not, look for "approval stopped half way" in the logs, and cancel the order on the board |
| Stop online bookings | Settings, as owner. Bookings already made stay |
| Replace the key for names and numbers | Put the new key in front: `DATA_KEY=new,old`, and restart. **Never remove the last one in the list.** Fingerprints of numbers and the cookies of remembered guests are made from it: without it a "no" to messages is no longer found, and neither is a number that should be deleted |
| A guest wants to be deleted | Guests, "Delete a phone number", as owner. See `PRIVACY.md` |
| Undo the last migration | `cd backend && uv run --env-file ../.env alembic downgrade -1`. Undoing 0006 deletes remembered guests and their consents; undoing 0005 deletes bookings and requests to staff; undoing 0004 deletes chats, offers and requests; undoing 0003 deletes all orders |
| Start again with demo data | `make reset-db` deletes this project's database |
| Find a request | Every answer has `X-Request-ID`. Search the JSON logs for it |

## Backup

```bash
make backup    # writes backups/mehmaan-<time>.dump and deletes those older than 14 days
```

Run it once a day, for example with cron. **Nothing does that by itself yet**, because there is no server. A backup on the same disk does not survive the disk, so copy it somewhere else.

Three things are not in the file, and all are needed. Keep them in a password manager, not beside the backups:

| What | Without it |
|---|---|
| `DATA_KEY` | Orders, menu and staff accounts work. Names, numbers and notes cannot be read by anybody, for ever. Remembered guests are not recognised |
| `TABLE_TOKEN_KEY` | Every printed table code is useless and has to be printed again |
| The logs since the backup | Guests who were deleted since then come back |

The file holds chats as plain text, and only its owner can read it on the machine.

## Restore

Tested with every run of the tests (`backend/tests/test_backup.py`): every row of every table comes back the same, and the app runs on it.

1. `make restore FILE=backups/mehmaan-<time>.dump NAME=mehmaan_restored`. This makes a **new** database, never touches an existing one, applies newer migrations, and checks that `DATA_KEY` can read the names. If that check fails, find the whole value that `DATA_KEY` had when the backup was made before going on, and run `cd backend && uv run --env-file ../.env python -m app.cli check-key` again.
2. Stop the API and the worker.
3. In `.env`, change the name at the end of `DATABASE_URL` and `OWNER_DATABASE_URL`, and `DB_NAME`.
4. **Repeat the deletions**, with the logs of API and worker since the backup:
   `cd backend && uv run --env-file ../.env python -m app.cli erase-again api.log`. Doing it twice does no harm.
5. Start the API and the worker. Open screens notice it by themselves.
6. Orders sent after the backup are lost. Ask in the kitchen, and go by the paper.

The logs go to standard output. Keep them in files for at least 14 days, or step 4 is impossible.

## Traces

Why did the assistant say that? More, "Assistant chats", as owner: each step, with tool, arguments, time and cost.
