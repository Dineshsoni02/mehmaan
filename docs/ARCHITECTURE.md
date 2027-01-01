# Architecture

```mermaid
flowchart LR
  P[Diner's phone] --> W[Next.js web app]
  T[Staff tablet] --> W
  W -- "/api/*" --> A[FastAPI]
  A --> D[(Postgres)]
  K[Worker] --> D
  D -- NOTIFY --> A
  A -. "only with a key" .-> M[Model provider]
```

- **Web** (`web/`): Next.js. Renders the diner's first page with data in it, and passes `/api/*` on to the API, so the browser sees one origin.
- **API** (`backend/src/app`): all rules live here. Holds no state that matters; it can restart at any time.
- **Worker** (`python -m app.worker`): closes unanswered orders and requests each second, tidies old rows each minute. Two at once are harmless.
- **Postgres:** the only store. Also carries live notifications.

## Tenants

Three database roles: an administrator that only creates the others, an owner for migrations and seed, and the app role for API and worker. The app role cannot bypass row-level security, and the API refuses to start with a role that can. Each transaction sets `app.tenant_id` for its own duration, so a pooled connection carries nothing over. Foreign keys include the tenant, so a row cannot point into another restaurant.

`tenant_directory` maps a restaurant code to its ID before a tenant is known, and has no row-level security on purpose. `worker_heartbeats` holds no restaurant data.

## Sending an order

1. The cart is on the server. The phone sends "make it 3", never "one more", so a repeat does no harm.
2. Submit names the cart, its version and the total the diner saw.
3. In one transaction the API locks the cart, the visit and the dishes (in ID order), then checks version, stock and price, copies names and prices into the order, takes the portions, and writes the history and the live event.
4. A cart can become only one order: the database has a unique constraint on it. A second submit gets the first order back.

The diner is told "sent" only after the commit.

## Order states

```mermaid
stateDiagram-v2
  [*] --> awaiting_staff
  awaiting_staff --> accepted: staff
  awaiting_staff --> rejected: staff, or time ran out
  awaiting_staff --> cancelled: diner
  accepted --> preparing: staff
  preparing --> ready: staff
  ready --> served: staff
  accepted --> cancelled: staff
  preparing --> cancelled: staff
```

The reason for closing is stored with the order, so the diner can be told whether staff refused or nobody answered. Portions go back on the menu only if cooking had not started.

## Actions that staff must approve

Cancelling an order that staff have accepted, and a dish at no charge.

```mermaid
flowchart LR
  Q[guest taps or asks the assistant] --> V[(approvals row: arguments, fingerprint, expiry)]
  V --> C[check] --> I[ask: waits]
  I -- approved --> R[recheck] -- still right --> E[execute] --> T[tell the guest]
  I -- rejected or expired --> T
  R -- changed --> T
```

- The row decides. Staff's answer is a compare-and-set on it, so of two people at once one wins and the other is told.
- The graph (`app/approval_flow.py`) saves its steps in Postgres. After a restart, a sweep finds decided rows that are not finished and goes on from the saved step.
- `execute` locks the order, checks the fingerprint and the world again, acts, and marks the row as done, in one transaction. Running it again does nothing.
- No model is in this graph, so nothing can change between the yes and the action.

## Bookings

A public page without a session. The link to a booking is derived from the request's own key, so sending twice gives the same booking, and only a hash of it is stored. The smallest free table that fits is held. Two bookings can never overlap on a table: the database has an exclusion constraint on table and time. Times are stored in UTC and shown in the restaurant's time zone.

## Remembered guests

A guest who says yes gets a row in `customers` and a cookie that is worked out from its random ID. Each new visit of that phone points to the row. The worker counts visits and spending from the orders once a minute and sorts guests into groups (`app/segments.py`). `may_be_written_to` in `app/customers.py` is the only list of recipients. Nothing in the app sends a message.

`app/erasure.py` is the only place that deletes a person. A new table that can hold something about a guest has to be added there, and `test_erasure.py` looks through all tables for what was left.

## Live updates

Server-sent events. Each restaurant has a counter that is raised inside the transaction that makes the change, so numbers have no gaps and appear in order. An event says only what kind of thing changed and which order.

The stream sends a beat every 5 seconds. A screen that hears nothing for 12 seconds shows a banner and reconnects with the last number it saw. On every connect it also reads the whole list again, so nothing can be missed, however long it was away. Each beat also checks that the session is still valid.

## The assistant

```mermaid
flowchart LR
  B[begin] --> R{route}
  R --> S[menu / order / support / booking]
  S <--> T[tools]
  R --> P[call a person]
  R --> O[off topic]
  T -- staff were asked --> C
  S --> C[close]
  P --> C
  O --> C
```

1. `POST /api/diner/chat/messages` stores the message and answers at once. A runner in the API process takes waiting messages, one at a time per chat, under a lease, so two API processes cannot answer the same one.
2. The router picks a skill. A skill may call only its own tools (`app/ai/tools.py`). Who is asking comes from the session, never from the model.
3. The model's words pass `app/ai/say.py` by the sentence. What is shown is stored as an event, and the phone reads the events as a stream with numbers.
4. `close` adds what code must say: the real total, the allergen facts.

Every model call goes through `app/ai/guard.py`: switch, daily cap, time limit, one retry, pause after failures. When the guard says no, the chat says that the assistant is unavailable, and the menu works as always.

Memory is LangGraph's Postgres store in the schema `assistant_memory`. Prompts are files in `app/prompts/`, and the trace of each answer names their versions.

**Search vectors** are made by the API process, which has the model loaded, once a minute for dishes that changed.

## Money

Integers in paise. Tax is added up per rate; CGST and SGST are half each, rounded half up. An offer is taken off before tax, spread over the dishes it covers. The total is rounded to the nearest rupee, and the difference is shown as its own line.
