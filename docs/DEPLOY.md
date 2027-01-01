# Deployment

Not deployed. Hosting for the API and the database is Dinesh's choice, and the options and their current prices have not been researched.

What the host must offer:

- One always-on process for the API and one for the worker. The worker closes unanswered orders every second, so a host that puts idle processes to sleep does not fit.
- Postgres 17 where roles without superuser rights can be created. `pgvector` and `btree_gist` are needed.
- Streams that stay open for minutes and are not buffered.
- A place for secrets, above all `DATA_KEY`: see the runbook.
- HTTPS, with `COOKIE_SECURE=true`.
- The addresses of its proxies, for `TRUSTED_PROXIES`, and the header in which they put the visitor's address (`CLIENT_IP_HEADER`, normally `x-forwarded-for`).
- About 700 MB of memory for the API with the search model, about 200 MB without it.

To check first: the plan puts the web app on Netlify, and the live stream passes through it. If its limit on response time cuts streams, screens reconnect by themselves, but each cut costs a reconnect. Then the stream should go to the API directly.
