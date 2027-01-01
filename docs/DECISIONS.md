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
| 21 | `/readyz` also fails when only the worker is down | The shared standard says so | See the challenge in `reports/M2.md` |
| 22 | The total is rounded to a whole rupee for each round | Cash is paid in rupees | Several rounds can differ by a rupee or so from one bill |
| 23 | Staff accounts are made with a command | No screen for it in the plan | The owner needs help to add staff |
