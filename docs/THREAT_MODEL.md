# Threat model (M0 to M2, before the assistant)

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
| Injected scripts | React escapes text; strict Content-Security-Policy | Browser test for model output comes in M3 (X-SEC-04) |
| Secrets in git | `.env` is ignored, gitleaks before commit and in CI | X-SEC-05 |

## Known gaps

- **A visitor can forge `X-Forwarded-For`.** Measured on Next.js 16.5.3 with `curl -H 'X-Forwarded-For: 6.6.6.6'`: the value reaches the API unchanged. Local development uses that header, which is harmless on 127.0.0.1. In production set `CLIENT_IP_HEADER` to a header that the host always overwrites. If it is left empty, all visitors count as one address.
- Anyone who scans a table's code during a visit sees that table's orders.
- Rate limits are per API process.
- The OWASP list for LLM applications follows in M3, with the assistant.
