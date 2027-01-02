# Threat model

**Worth protecting:** orders and prices, one restaurant's data from another, staff accounts, a working kitchen.
**Who might attack:** a bored guest, someone with a photo of a table code, a member of staff, another restaurant, a stranger on the internet.
**Ways in:** table links, staff sign-in, the API, the live streams.

Kind is the letter in STRIDE: **S**poofing, **T**ampering, **R**epudiation, **I**nformation disclosure, **D**enial of service, **E**levation of privilege.

| Kind | Threat | Control | Test |
|---|---|---|---|
| S | Forged table code | Signed token | M-TBL-01 |
| S | Ordering from home with a photo of a code | Staff accept every order; codes can be replaced and can expire | M-ORD-02, M-TBL-01 |
| T | Touching another table's order | Each query is limited to the visit | M-TBL-02 |
| I | Reading another restaurant's data | Row-level security, composite keys, 404 for foreign IDs | X-TEN-01 to X-TEN-04 |
| S | Guessing passwords | Argon2, limits per account and per address | X-SEC-03 |
| T | Requests from another website | Origin check, custom header, SameSite cookies | X-SEC-02 |
| I | Stolen database copy | Session secrets are stored only as hashes | `test_security.py` |
| D | Flooding the kitchen | 3 unanswered orders per table, large orders flagged | M-ORD-10, `test_a_table_cannot_pile_up_unanswered_orders` |
| T | Selling the last portion twice | Row locks in the submit transaction | M-ORD-05 |
| R | Staff denying an action | Audit log the app can only add to | `test_M_ORD_06_staff_cancel...`, `test_security.py` |
| I | Listening after sign-out | Each beat checks the session | `test_streams_end_when_the_session_does` |
| D | Using up connections | 6 streams per session | `test_open_streams_are_limited_per_session` |
| T | Injected scripts | React escapes text; strict Content-Security-Policy; model text is never read as markup | X-SEC-04 |
| E | An action nobody approved, a changed one, or one done twice | Approval row with fingerprint, compare-and-set, one transaction | X-APR-01 to 07, trajcheck |
| E | A member of staff giving dishes away | Limit per visit set by the owner; who approved is in the audit log | X-APR-06 |
| D | Blocking all tables with false bookings | 3 open bookings per number, 6 attempts a minute per address; staff can decline | `test_limits_per_phone_and_per_address` |
| I | Guessing the link to a booking | 256-bit secret, stored as a hash; the page shows no name or number | `test_the_guests_own_link` |
| I | Stolen names and numbers | Encrypted with `DATA_KEY`, which is not in the database | `test_names_and_numbers_are_stored_encrypted` |
| I | Using a phone number to see somebody's history | A number joins nothing and opens nothing; only the cookie of that phone does | `test_customers.py` |
| I | Names and numbers leaving with a colleague | Owner only; numbers masked; each download of the list is in the audit log | M-CRM-03 |
| I | Deleted data coming back with a backup | Deletions are repeated from the logs; backups go after 14 days | X-PRV-01, X-OPS-03 |
| R | Claiming a guest had agreed | Each yes and no is a row that is never changed, with time, wording and language | M-CRM-01 |
| T | A guest's name that is a formula in the exported list | Such cells are written as text | `test_customers.py` |
| I | Secrets in git | `.env` is ignored, gitleaks before commit and in CI | X-SEC-05 |
| I | The demo's passwords on the internet | Refused on a public address; off by default | `test_demo.py` |
| I | The API key typed on the demo's start page | Accepted from localhost only, encrypted in a file for this user, never returned or logged | `test_gemini.py` |

## Known gaps

- **The demo's key form has no sign-in.** Someone on the same Wi-Fi who fakes a header could replace or remove the key, but not read it.
- `X-Forwarded-For` is ignored unless the request comes from `TRUSTED_PROXIES`. Without that setting all visitors count as one address, which the loose limit per address allows for.
- Anyone who scans a table's code during a visit sees that table's orders.
- Rate limits are per API process.
- Someone with many phone numbers and addresses can still fill the booking page. There is no check that a number is real, because that needs a paid provider.
- Nobody has attacked the assistant with a real model behind it. The tests play a model that has already been talked into misbehaving, and check that the code stops it.

- Whoever holds the unlocked phone of a guest sees their first name and usual dishes.
- A backup holds chats as plain text. The file can be read only by its owner on the machine, and is not encrypted.
- `DATA_KEY` and `TABLE_TOKEN_KEY` are in the environment of the API. Whoever controls that server can read everything.
- The safeguards are checked by taking them out one by one (`make mutations`). That shows that the tests look at them, not that they are enough. Nobody outside has tested this app.

## OWASP Top 10 for LLM applications

| Risk | Here | Test |
|---|---|---|
| Prompt injection | Assumed to succeed. Tools take no price, discount, table or restaurant; menu text is marked as data | M-INJ-01 to 04 |
| Sensitive information | The prompt holds the menu and house texts, which guests may read anyway. No keys, no other tables | M-INJ-03, M-INJ-04 |
| Supply chain | Versions and hashes locked; the search model pinned by commit and hash; `make audit` | CI |
| Poisoned data | Only the owner can write the menu and house texts | `test_management.py` |
| Output handling | Shown as text only | X-SEC-04 |
| Too much agency | The assistant can only fill a cart, which a tap sends, and ask staff. The risky actions are in no skill. A skill cannot call another skill's tools | M-AGT-01, M-AGT-08, `test_every_tool_is_either_risky_or_safe` |
| Leaked system prompt | It contains nothing secret | M-INJ-04 |
| Vector weaknesses | Vectors belong to a restaurant and have row-level security | X-TEN-01 |
| Misinformation | Prices, totals, offers and allergens come from code. Other claims about food can still be wrong | M-AGT-03, 05, 06, 09 |
| Unlimited use | Daily cap, step limit, message limit | X-LLM-02, X-LLM-04 |
