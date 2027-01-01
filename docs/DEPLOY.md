# Deployment

Not deployed. Hosting for the API and the database is Dinesh's choice, and the options and their current prices have not been researched in M0 to M2.

What the host must offer:

- One always-on process for the API and one for the worker. The worker closes unanswered orders every second, so a host that puts idle processes to sleep does not fit.
- Postgres 17 where roles without superuser rights can be created. `pgvector` from M3.
- Streams that stay open for minutes and are not buffered.
- HTTPS, with `COOKIE_SECURE=true`.
- A header with the visitor's address that the host always overwrites, for `CLIENT_IP_HEADER`.

To check first: the plan puts the web app on Netlify, and the live stream passes through it. If its limit on response time cuts streams, screens reconnect by themselves, but each cut costs a reconnect. Then the stream should go to the API directly.
