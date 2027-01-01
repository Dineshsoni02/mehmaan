# Personal data (M0 to M2)

Diners are not asked for a name, phone number or email.

| Data | Why | Kept |
|---|---|---|
| Random session ID for a phone, as a hash | To know which table it ordered from | Row is kept with the order; the session itself ends with the visit |
| Orders of a table | To cook and bill | No automatic deletion yet |
| Staff name, username, password hash | Sign-in and audit | Until the account is removed |
| Staff actions | Audit | No automatic deletion yet |
| IP address | Rate limits, in memory only; not written to the logs | Minutes |

Cookies: session, language, theme. No tracking.

Retention periods for orders and audit entries are a decision for the restaurant and are open. Deleting a customer's data is part of M5, when customer records exist. Before a real pilot Dinesh decides whether a legal check is needed (India's DPDP Act).
