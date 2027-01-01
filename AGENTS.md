# For coding agents

- Plan first: `docs/reports/` says what exists. Finish one milestone before the next.
- Commands: `make help`. Run `make check` before every commit.
- Look up current library documentation. Next.js 16, Tailwind 4, Zod 4 and SQLAlchemy 2.1 differ from older versions.

## Rules the code depends on

- **Money** is whole paise in integers. No floats, no `/`. Only `backend/src/app/money.py` computes totals; the browser never does for an order.
- **Tenants:** open transactions only with `Database.tenant_tx`. Every new table with restaurant data has `tenant_id`, foreign keys that include it, and `protect()` in its migration. Tests read the table and endpoint lists from the app and fail if one is missed.
- **Changing requests** go through `StaffTx` or `DinerTx`, and answer with `tx.reply()`, which stores the answer for the idempotency key. Anything else breaks safe retries.
- **Order states** change only through `move()` in `orders.py`. It checks the transition, writes the history, puts stock back and sends the live event, all in one transaction.
- **Lock order:** cart, table visit, order, approval, menu items by id, tenant counter. Another order can deadlock.
- **Assistant:** the model proposes, code decides. A new tool goes into `SAFE` or `RISKY` in `app/ai/tools.py`, takes no price, table or restaurant, and never pauses. Tests use `tests/fake_brain.py`; never report its answers as quality.
- **Risky actions:** only through `approvals.py`. The action goes into a tool in `APPROVED_ONLY`, never into a skill. No model call and no pause inside it.
- **Personal data** is sealed with `Vault` and never goes into events, logs, the audit log or `tx.reply()`.
- **Deleting a person** happens only in `erasure.py`. A new table with something about a guest goes in there, and into `a_full_visit` in `test_erasure.py`.
- **Recipients** come only from `may_be_written_to`. Nothing sends messages.
- **Queries** on a restaurant's table name `tenant_id`, although row-level security would also hide the rest. The tests watch for it.
- **Live events** only say that something changed. Screens read the list again.
- **Text:** every string is in `web/src/lib/strings.ts`, in English and Hindi.
- **Colour:** use the roles in `web/src/app/globals.css`. `haldi` means "add this"; `chilli` means a person must act now.
- Synthetic data only. Never commit `.env`. No AI attribution in commits.
