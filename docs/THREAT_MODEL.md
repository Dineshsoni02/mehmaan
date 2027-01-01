# Threat model

**Worth protecting:** orders and prices, one restaurant's data from another, staff accounts, a working kitchen.
**Who might attack:** a bored guest, someone with a photo of a table code, a member of staff, another restaurant, a stranger on the internet.
**Ways in:** table links, staff sign-in, the API, the live streams.

| Threat | Control | Test |
|---|---|---|
| Forged table code | Signed token | M-TBL-01 |
| Ordering from home with a photo of a code | Staff accept every order; codes can be replaced and can expire | M-ORD-02, M-TBL-01 |
| Touching another table's order | Each query is limited to the visit | M-TBL-02 |
| Reading another restaurant's data | Row-level security, composite keys, 404 for foreign IDs | X-TEN-01 to X-TEN-04 |
| Guessing passwords | Argon2, limits per account and per address | X-SEC-03 |
| Requests from another website | Origin check, custom header, SameSite cookies | X-SEC-02 |
| Stolen database copy | Session secrets are stored only as hashes | `test_security.py` |
| Flooding the kitchen | 3 unanswered orders per table, large orders flagged | M-ORD-10, `test_a_table_cannot_pile_up_unanswered_orders` |
| Selling the last portion twice | Row locks in the submit transaction | M-ORD-05 |
| Staff denying an action | Audit log the app can only add to | `test_M_ORD_06_staff_cancel...`, `test_security.py` |
| Listening after sign-out | Each beat checks the session | `test_streams_end_when_the_session_does` |
| Using up connections | 6 streams per session | `test_open_streams_are_limited_per_session` |
| Injected scripts | React escapes text; strict Content-Security-Policy; model text is never read as markup | X-SEC-04 |
| Secrets in git | `.env` is ignored, gitleaks before commit and in CI | X-SEC-05 |

## Known gaps

- `X-Forwarded-For` is ignored unless the request comes from `TRUSTED_PROXIES`. Without that setting all visitors count as one address, which the loose limit per address allows for.
- Anyone who scans a table's code during a visit sees that table's orders.
- Rate limits are per API process.
- Nobody has attacked the assistant with a real model behind it. The tests play a model that has already been talked into misbehaving, and check that the code stops it.

## OWASP Top 10 for LLM applications

| Risk | Here | Test |
|---|---|---|
| Prompt injection | Assumed to succeed. Tools take no price, discount, table or restaurant; menu text is marked as data | M-INJ-01 to 04 |
| Sensitive information | The prompt holds the menu and house texts, which guests may read anyway. No keys, no other tables | M-INJ-03, M-INJ-04 |
| Supply chain | Versions and hashes locked; the search model pinned by commit and hash; `make audit` | CI |
| Poisoned data | Only the owner can write the menu and house texts | `test_management.py` |
| Output handling | Shown as text only | X-SEC-04 |
| Too much agency | The assistant can only fill a cart; a tap sends it. A skill cannot call another skill's tools | M-AGT-01, `test_every_tool_is_either_risky_or_safe` |
| Leaked system prompt | It contains nothing secret | M-INJ-04 |
| Vector weaknesses | Vectors belong to a restaurant and have row-level security | X-TEN-01 |
| Misinformation | Prices, totals, offers and allergens come from code. Other claims about food can still be wrong | M-AGT-03, 05, 06, 09 |
| Unlimited use | Daily cap, step limit, message limit | X-LLM-02, X-LLM-04 |
