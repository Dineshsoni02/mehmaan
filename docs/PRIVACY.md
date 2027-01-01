# Personal data

Diners are not asked for a name, phone number or email.

| Data | Why | Kept |
|---|---|---|
| Random session ID for a phone, as a hash | To know which table it ordered from | Row is kept with the order; the session itself ends with the visit |
| Orders of a table | To cook and bill | Until the owner sets `RETAIN_RECORDS_DAYS` |
| Chat with the assistant, and what it remembers | To answer and continue | 30 days (`RETAIN_CHAT_DAYS`), then deleted everywhere |
| Requests to staff, with a short text | So that someone comes | With the visit |
| Staff name, username, password hash | Sign-in and audit | Until the account is removed |
| Staff actions | Audit | Until the owner sets `RETAIN_RECORDS_DAYS` |
| IP address | Rate limits, in memory only; not written to the logs | Minutes |

Cookies: session, language, theme. No tracking.

**With an API key, chat messages are sent to the model provider (Anthropic),** together with the menu, the house texts and the cart. Never sent: table, session, staff names. The chat asks guests not to write personal details, but cannot stop them. Without a key nothing leaves the machine. The search model runs locally. LangSmith tracing, which comes with LangChain, is switched off in code.

Retention periods for orders and audit entries are a decision for the restaurant and are open. Deleting a customer's data is part of M5, when customer records exist. Before a real pilot Dinesh decides whether a legal check is needed (India's DPDP Act).
