# Load test (M-LOAD-01)

`make load` starts the API, the worker and the web app as in production, on a database of its own, and plays **5 restaurants with 12 tables each and 30 open boards** over HTTP. "Submit" means that all 60 tables send an order at the same moment. "First page" is the whole menu page as the server draws it. The limits per address are raised, because one machine plays everybody; all others stay. The assistant is off. "API" goes straight to the API, "Web" through the web app, as phones do.

**This says where it gets tight, not what a server will do.** It was a laptop that other programs kept very busy, and the player ran on it too.

## Result

2 January 2027, MacBook with 10 cores (Apple silicon), macOS 27.3, Postgres in Docker. Load average 20 before and 16 after, and above 30 in between. **No errors, and no board missed an order.** Times are milliseconds until the whole answer is there. The last column is processor time, where 100 is one core.

| What | At once | Requests | Per second | p50 ms | p95 | p99 | CPU, % of a core |
|---|---|---|---|---|---|---|---|
| API: menu | 10 | 600 | 98 | 70 | 267 | 674 | API 65, worker 3, web 0, postgres 33, player 14 |
| API: menu | 50 | 600 | 159 | 293 | 462 | 497 | API 89, worker 2, web 0, postgres 29, player 16 |
| API: menu | 100 | 600 | 131 | 670 | 1535 | 2580 | API 83, worker 3, web 0, postgres 29, player 15 |
| API: submit, 30 boards open | 60 | 60 | 18 | 2069 | 3038 | 3232 | API 61, worker 5, web 0, postgres 70, player 7 |
| API: submit, 30 boards open | 60 | 60 | 68 | 428 | 831 | 881 | API 94, worker 2, web 0, postgres 82, player 10 |
| API: submit, 30 boards open | 60 | 60 | 58 | 490 | 965 | 1030 | API 88, worker 3, web 0, postgres 80, player 10 |
| API: order to board, after the guest's answer | | 1080 | | 218 | 1284 | 1822 | 0 not heard |
| Web: menu | 10 | 600 | 199 | 44 | 108 | 161 | API 96, worker 2, web 38, postgres 19, player 20 |
| Web: menu | 50 | 600 | 183 | 270 | 333 | 365 | API 96, worker 2, web 28, postgres 27, player 19 |
| Web: menu | 100 | 600 | 192 | 464 | 1171 | 2033 | API 95, worker 3, web 28, postgres 25, player 21 |
| Web: first page | 10 | 180 | 45 | 211 | 329 | 341 | API 91, worker 2, web 90, postgres 61, player 10 |
| Web: first page | 50 | 180 | 43 | 986 | 2249 | 2912 | API 90, worker 2, web 75, postgres 35, player 9 |
| Web: submit, 30 boards open | 60 | 60 | 71 | 440 | 795 | 837 | API 96, worker 1, web 9, postgres 66, player 10 |
| Web: submit, 30 boards open | 60 | 60 | 68 | 481 | 831 | 879 | API 89, worker 3, web 7, postgres 71, player 10 |
| Web: submit, 30 boards open | 60 | 60 | 25 | 709 | 1933 | 2368 | API 47, worker 3, web 3, postgres 92, player 5 |
| Web: order to board, after the guest's answer | | 1080 | | 225 | 655 | 814 | 0 not heard |

## What gets tight first

**The one API process.** Python uses one core, and that core is nearly full (83 to 96 %) whenever more guests at once no longer give more answers per second, while Postgres and the player still have room. Through the web app, 10 menus at once already give as many per second as 50 or 100; more guests only wait longer. For first pages the web app's own process is almost as full (75 to 90 %).

It is not the number of database connections: with 50 instead of 20 (`DB_POOL_SIZE=50 DB_MAX_OVERFLOW=0`) the same test gave 139 to 166 menus per second, against 98 to 159.

60 tables that all order in the same second is far more than 5 real restaurants would do. If it is ever needed: a second API process, which first needs a shared counter for the limits (decision 6).

## The same test at a worse moment

Three more runs, all kept here because they show what happens when the machine has no time left:

| Load average before | Result |
|---|---|
| 38 | 57 of the 1,800 menus asked straight from the API were refused. About 30 per second |
| 23, with the safeguard checks using the same Postgres | 40 of the 1,800 menus asked through the web app were refused |
| 16, with 50 connections | No errors |

Refused means: a request that waits 5 seconds for a database connection gets "please try again" (503) instead of waiting on. In every run, each order that was sent was answered, and all six boards of its restaurant heard of it. In some runs single rounds of submits were two to four times slower than the others (18 instead of about 65 per second). Why was not looked into; the load of the machine changed from second to second.
