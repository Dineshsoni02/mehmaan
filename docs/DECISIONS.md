# Decisions

| # | Decision | Why | Cost |
|---|---|---|---|
| 1 | The migration role is not a superuser | A superuser ignores row-level security, so mistakes would stay hidden | One more role |
| 2 | Foreign keys include the tenant | The database itself refuses a cross-restaurant link | Wider keys |
| 3 | `/api` is passed on by `proxy.ts` at run time, not by `rewrites()` | The address is not baked into the build, as container-ready code needs | One hop through Next.js |
| 4 | One font (Anek Devanagari, variable) for both scripts | English and Hindi match in weight and size | The font sits high, so boxes need an optical correction |
| 5 | TypeScript 6, not 7 | The linter cannot use version 7 yet | Slower type checks |
| 6 | Rate limits are counted in the API process | Enough for one API process | Needs a shared counter before a second one runs |
| 7 | The limit per address is loose | A whole restaurant shares one Wi-Fi address | The limits per session and per sign-in do the work |
| 8 | A new table code signs out phones that used the old one | Otherwise replacing a misused code achieves nothing | Honest guests must scan again |
| 9 | Cart on the server | Survives a dropped connection, a reload and a dead battery | A request per tap; quick taps are merged |
| 10 | Cart ID and version are the key for submit | Protects even when the phone forgot that it had sent | None found |
| 11 | Submit carries the total the diner saw | A price change is shown before the order, not after | One more possible refusal |
| 12 | Everyone at a table sees all its orders; only the phone that sent one can cancel it | One bill per table, but a neighbour cannot cancel your food | A diner whose phone died must ask staff |
| 13 | At most 3 unanswered orders per table | Stops a prank from flooding the board | A large table may have to wait |
| 14 | Undo holds a step back for 5 seconds instead of reversing it | The plan's states have no way back, and the diner never sees a false "ready" | The diner hears of each step 5 seconds later. Accept is sent at once |
| 15 | Accepted and preparing share the column "In the kitchen" | Three columns fit a 1024 px tablet with large buttons | The state is a label, not a column |
| 16 | Events carry no order data | Nothing private can leak through a stream, and missing one is harmless | One more read per change |
| 17 | Tablets ring on all staff pages, every 4 seconds, and again 60 seconds after "I've seen it" | An order that was seen but not answered is still a problem | Can annoy. That is the point |
| 18 | The bell is made by the browser, not a sound file | Nothing to license | It cannot play until the page is touched, so a banner says so |
| 19 | No option is chosen in advance | A spice level nobody picked is a wrong order | One more tap |
| 20 | No free-text notes on orders | Not in the plan; staff would have to read them, and they invite personal data | "No onion" has to be said to staff |
| 21 | `/readyz` fails only for the database. `/workerz` fails when the worker is down. **Deviation from the shared standard, agreed** | A host must not stop ordering because a timer stopped | Two addresses to watch |
| 22 | The total is rounded to a whole rupee for each round | Cash is paid in rupees | Several rounds can differ by a rupee or so from one bill |
| 23 | Staff accounts are made with a command | No screen for it in the plan | The owner needs help to add staff |
| 24 | The model sits behind one small interface, `Brain`, with one real adapter | Tests need a stand-in, and a provider can be replaced | Features of one provider stay out of reach |
| 25 | The model never writes an amount, a percentage, "free" or "safe". It writes `[[total]]`, `[[price CODE]]` or `[[offer CODE]]` and code fills it in | A wrong price or a promise cannot be shown | Text appears by the sentence, and a harmless sentence is sometimes dropped |
| 26 | Allergen answers are sentences from code, from the dish's field only | The one answer that can hurt someone | They sound stiff |
| 27 | Money for a model call is set aside before it is made, at the highest possible price | Calls at the same time cannot pass the cap together | The cap is reached a little early |
| 28 | The chat on the phone is a list of stored events | A dropped stream continues without a gap or a repeat, and a reload shows the same chat | One row per sentence |
| 29 | An answer that was cut off by a restart is not run again; the guest is asked to repeat | Running it again could change the cart twice | One more message |
| 30 | LangGraph's own tables are in a separate schema with row-level security tied to the conversation | X-TEN-05 holds in the database, not only in code | A test has to notice when the library changes them |
| 31 | Exact vector comparison, no index | 400 dishes take milliseconds | Would need an index at many thousands |
| 32 | Up to 60 dishes the whole menu is in the prompt, above that only the search tool | See `EVALS.md` | The limit is a judgement until a real model is measured |
| 33 | The search model is optional and runs in the API process | No key, nothing leaves the machine | About 400 to 500 MB of memory |
| 34 | Offers are chosen by the guest, one at a time | No rules for combining them, and the guest sees what was used | A better offer may be overlooked |
| 35 | Visits, orders and audit are kept until the owner sets `RETAIN_RECORDS_DAYS`; chats go after 30 days (`RETAIN_CHAT_DAYS`) | Orders may be business records; a chat may hold something personal | The owner has to decide |
| 36 | `X-Forwarded-For` counts only when the request comes from an address in `TRUSTED_PROXIES` | A visitor could choose their own address | Has to be set when deployed, or all visitors share one address |
| 37 | Every tool is listed as safe or risky beside its definition, and a test fails if one is in neither | A forgotten risky tool would really run in a trajcheck recording | One more line per tool |
