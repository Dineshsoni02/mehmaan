# Personal data

Guests can order without telling anything about themselves. Two things are asked only from those who want them:

- **To be remembered on this phone.** Then the restaurant sees how often this phone came and what it ordered. Name and "vegetarian first" are optional.
- **To get offers.** Then a phone number. This is a separate question, and "no" at any time takes the number away.

Nothing is ticked beforehand. Every yes and no is stored with its time, the wording that was shown and the language. Guests who book a table are asked for a name and a phone number, and the form says what happens with them.

| Data | Why | Kept |
|---|---|---|
| Random session ID for a phone, as a hash | To know which table it ordered from | Row is kept with the order; the session itself ends with the visit |
| Orders of a table | To cook and bill | Until the owner sets `RETAIN_RECORDS_DAYS` |
| Chat with the assistant, and what it remembers | To answer and continue | 30 days (`RETAIN_CHAT_DAYS`), then deleted everywhere |
| Requests to staff, with a short text | So that someone comes | With the visit |
| Name and phone number of a booking, encrypted | To hold the table and to call back | Deleted 90 days after the visit (`RETAIN_BOOKINGS_DAYS`) |
| A guest who said yes: random ID, name, vegetarian or not, number, the owner's notes (name, number and notes encrypted), consents, visits and spending | To show usual dishes first, and for offers | 365 days after the last visit (`RETAIN_CUSTOMERS_DAYS`), or until they ask |
| Texts for messages that the owner keeps | To send by hand | Until the owner deletes them; they name no guest |
| Requests that staff decide, with a short text | To cancel an order or send a dish | With the visit. The saved steps of the workflow are deleted after a day |
| Staff name, username, password hash | Sign-in and audit | Until the account is removed |
| Staff actions | Audit | Until the owner sets `RETAIN_RECORDS_DAYS` |
| IP address | Rate limits, in memory only; not written to the logs | Minutes |

Only the owner sees remembered guests, chats and reports. Of a number they see the last four digits. Showing the whole number of a booking, downloading the list for a message, and opening a chat are written to the audit log. **The downloaded list is a file with whole numbers on the owner's computer**, and the app cannot delete it there.

Of bookings, staff see the name and the last four digits. Live events, logs, the audit log and stored answers hold neither name nor number.

Cookies: session, language, theme, and for guests who asked for it, the one that remembers them. No tracking.

## Deleting

| Who asks | How |
|---|---|
| A guest at a table | "Your details", "Delete my data". Works also without ever having been remembered |
| A guest with a booking | The button on the page of the booking |
| A guest who calls | The owner types the number under "Guests": finds remembered guests and bookings. A guest who left no number can only be found by name in the list |

What goes: name, number, notes, consents, chats with everything the assistant stored about them (also in LangGraph's tables), requests to staff, the texts of approvals, stored answers of the API, bookings. What stays: the order as part of the bill, without a person, and in the audit log that a random ID was deleted. `backend/tests/test_erasure.py` searches the whole database for what should be gone.

**Backups** still hold deleted data until they are deleted themselves, after 14 days (`BACKUP_KEEP_DAYS`). If one is restored, the deletions are repeated from the logs (see the runbook), which hold random IDs only. Keep the logs at least as long as the backups.

**With an API key, chat messages are sent to the model provider (Anthropic or Google, depending on the key),** together with the menu, the house texts and the cart. When the owner lets the assistant write a message, the name of the restaurant, the kind of guests and the name of the offer are sent, and nothing about any guest. Never sent: table, session, staff names, remembered guests, and bookings. The booking form is a page of its own that the assistant only links to. The chat asks guests not to write personal details, but cannot stop them. With a free Gemini key Google may use them to improve its products, so a real restaurant needs a paid one. Without a key nothing leaves the machine. The search model runs locally. LangSmith tracing, which comes with LangChain, is switched off in code.

## Open, for the owner

- How long orders and audit entries are kept (`RETAIN_RECORDS_DAYS`).
- Whether 365 days for remembered guests is right.
- Who answers a guest's request, and how they can be reached. The app names no address.
- Whether a legal check is needed before a real pilot (India's DPDP Act), above all of the wording of the two questions. This page is not legal advice.
