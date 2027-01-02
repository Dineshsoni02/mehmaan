# Decisions

| # | Decision | Why | Cost |
|---|---|---|---|
| 1 | The migration role is not a superuser | A superuser ignores row-level security, so mistakes would stay hidden | One more role |
| 2 | Foreign keys include the tenant | The database itself refuses a cross-restaurant link | Wider keys |
| 3 | `/api` is passed on by `proxy.ts` at run time, not by `rewrites()` | The address is not baked into the build, as container-ready code needs | One hop through Next.js |
| 4 | One text font (Anek Devanagari, variable) for both scripts, and Yatra One, after Indian sign painters, for big guest titles | English and Hindi match in weight and size | The font sits high, so boxes need an optical correction |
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
| 38 | An approval is a row in our own table. The LangGraph thread only waits, and may do nothing the row does not allow | The decision, the action and the audit entry share one transaction, so the action happens once | Two places hold the state; a sweep every 5 seconds brings them together |
| 39 | Each approval has its own small graph and thread, apart from the chat | The guest can go on chatting while staff think, and it works with the assistant off | One more graph |
| 40 | The assistant has no tool that cancels or gives anything. It can only ask; the risky tools belong to the approval graph | A model that is talked into something cannot even name the action | Two tools for one wish |
| 41 | Staff send back the fingerprint of the arguments they saw | What was approved is what was shown | None for staff |
| 42 | Marking an order ready or cancelled closes the open question about it | Nobody has to answer what no longer matters | The guest reads that it was too late |
| 43 | The only gift is one dish at no charge, up to a limit per visit that the owner sets (0: off) | Refunds and discounts are out of scope; this is a second, different risky action | A dish that needs a choice cannot be given |
| 44 | A booking holds a table at once, before staff confirm | Two guests cannot both be told "sent" for the last table | A prank can block tables: 3 open bookings per number, 6 attempts a minute per address, staff can decline |
| 45 | Bookings of one restaurant are saved one after the other (a lock), and the database refuses an overlap as well | Without the lock, bookings at the same moment waited for each other in a circle and failed with a deadlock. A test found it | None at this size |
| 46 | Walk-in guests and bookings do not know of each other | Nobody can know how long a walk-in stays | Staff have to keep the table free |
| 47 | Opening hours belong to a day of service that may end after midnight | 00:30 on Saturday is Friday's evening | One pair of hours for all days; no holidays yet |
| 48 | Names and numbers of bookings are encrypted by the app. Staff see the name and four digits; showing the number is written to the audit log | A copy of the database does not reveal them | If `DATA_KEY` is lost, they are lost |
| 49 | No message is sent when a booking is confirmed. The guest keeps a private link | Sending needs a paid provider and is out of scope | A guest who loses the link has to call. So bookings are off for new restaurants and the demo, and the switch says why |
| 50 | The assistant opens the booking form with day, time and people filled in, and never asks for a name or number | Personal data stays out of the model and of the chat | One more page |
| 51 | A guest is a phone that said yes, known by a cookie. A number never joins two phones | Nobody checks that a number belongs to the guest, so it must not open anybody's history | The same person on a new phone starts again |
| 52 | Two separate questions, neither ticked beforehand: to be remembered, and to get offers. A number is asked for only after the second | A yes to one is not a yes to the other | Fewer numbers |
| 53 | A "no" counts for the number, on whichever phone it was said | Otherwise an older yes on another phone would bring messages back | The fingerprint of the number stays after the no |
| 54 | Groups: new (1 visit, in the last 30 days), regular (3 or more in 90), lapsed (none for 60), high value (a sum in 180 days that the owner sets). One guest can be in several | The plan names the groups but no limits | The limits are a guess until an owner has used them |
| 55 | Message texts come from a template. The assistant can write one instead, and code refuses prices, numbers and links in it and fills in the offer | A template always works; a model may promise something | Plain texts |
| 56 | Recipients are worked out at the moment of the download, which is written to the audit log | A guest who said no an hour ago is not in the file | The file itself is out of our hands afterwards |
| 57 | Deleting removes the chat, the assistant's memory, steps, requests, stored answers, consents, name, number and bookings. The order stays, without a person | The order is the restaurant's bill | An order that only one person would place could still be recognised by who knows them |
| 58 | Each deletion is one line in the logs, with random IDs only. After a restore these lines are played again | A backup brings back whoever was deleted after it | Logs must be kept at least as long as backups |
| 59 | The owner can read chats with their steps. Opening one is written to the audit log | Without it nobody finds out why an answer was wrong | Guests should know: it is in `PRIVACY.md` |
| 60 | Reports are counted when asked for, not stored | No second truth that can go stale | 90 days of a large restaurant will take longer one day |
| 61 | The tests watch every SQL statement of the app, and fail if one on a restaurant's table does not name the restaurant | Row-level security hid forgotten filters from every other test | Tests that do so on purpose have to say it |
| 62 | Backup and restore use `pg_dump` inside the database container, as superuser | Same version as the server; row-level security hides rows from everybody else | A hosted database needs its own way, see `DEPLOY.md` |
| 63 | Restoring only works into a new database | A slip cannot overwrite the running one | The address has to be changed afterwards |
| 64 | Pictures of all screens are taken in every test run | The script was broken and nobody saw it, because CI left it out | About 2.5 of 11 minutes of browser tests on GitHub |
| 65 | `DEMO_MODE` shows a start page with table links and the demo passwords. It is off unless `make dev` or `make prototype` sets it, its addresses do not exist without it, and the app refuses to start with it on a public address | Anyone can try both sides in a minute, and the passwords cannot end up online by mistake | Everyone on the same Wi-Fi can use the demo while `make prototype` runs |
| 66 | IDs and copying have a second way for plain `http` | Browsers keep `crypto.randomUUID` and the clipboard for https and localhost. On a phone on the Wi-Fi every request failed, and no test had noticed | A few lines and a test that takes both away |
| 67 | The assistant also runs on Gemini, behind the same `Brain` interface. The key decides the provider | One class and no change to the graph, the limits or the checks. Tests run it against a local stand-in | Two providers to keep working. Answer quality is not measured for either |
| 69 | While a Gemini model answers 503, 500 or 429, a smaller one takes over for five minutes | Seen on the first day with a real key: the bigger model was overloaded and every guest got an apology | Simpler answers in that time |
| 68 | The demo's start page takes the API key, and the server keeps it in an encrypted file, not the browser | The server makes the calls. Anything in a page's local storage can be read by every script on that page | `DATA_KEY` is in `.env` on the same computer, so this protects a copied file, not the computer |
| 70 | The look: jamun plum, marigold, and a toran, the door garland that welcomes guests. The example dishes have photos from Wikimedia Commons, matched by name and credited; every other dish gets a drawing | The name means "guest". Photos sell food better, and a drawing fits any dish a restaurant adds | They show a similar dish, not the restaurant's own; uploading its own photos is not built |
| 71 | Animations use CSS and the browser's own functions where possible: plates turn in while scrolling, a dish flies to the order. Nothing waits for them, and "reduce motion" switches them off | No extra library | Browsers without scroll animations show still plates |
