# Personal data

Guests at a table are not asked for a name, phone number or email. Guests who book a table are asked for a name and a phone number, and the form says what happens with them.

| Data | Why | Kept |
|---|---|---|
| Random session ID for a phone, as a hash | To know which table it ordered from | Row is kept with the order; the session itself ends with the visit |
| Orders of a table | To cook and bill | Until the owner sets `RETAIN_RECORDS_DAYS` |
| Chat with the assistant, and what it remembers | To answer and continue | 30 days (`RETAIN_CHAT_DAYS`), then deleted everywhere |
| Requests to staff, with a short text | So that someone comes | With the visit |
| Name and phone number of a booking, encrypted | To hold the table and to call back | Deleted 90 days after the visit (`RETAIN_BOOKINGS_DAYS`) |
| Requests that staff decide, with a short text | To cancel an order or send a dish | With the visit. The saved steps of the workflow are deleted after a day |
| Staff name, username, password hash | Sign-in and audit | Until the account is removed |
| Staff actions | Audit | Until the owner sets `RETAIN_RECORDS_DAYS` |
| IP address | Rate limits, in memory only; not written to the logs | Minutes |

Staff see the name and the last four digits. Showing the whole number is written to the audit log. Live events, logs, the audit log and stored answers hold neither name nor number.

Cookies: session, language, theme. No tracking.

**With an API key, chat messages are sent to the model provider (Anthropic),** together with the menu, the house texts and the cart. Never sent: table, session, staff names, and bookings. The booking form is a page of its own that the assistant only links to. The chat asks guests not to write personal details, but cannot stop them. Without a key nothing leaves the machine. The search model runs locally. LangSmith tracing, which comes with LangChain, is switched off in code.

Retention periods for orders and audit entries are a decision for the restaurant and are open. Deleting a customer's data is part of M5, when customer records exist. Before a real pilot Dinesh decides whether a legal check is needed (India's DPDP Act).
