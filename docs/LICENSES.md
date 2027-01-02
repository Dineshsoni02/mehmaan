# Licences

Direct dependencies. Full versions are in `backend/uv.lock` and `web/package-lock.json`. Read from package metadata on 2027-01-01.

| Python | Licence | | Web | Licence |
|---|---|---|---|---|
| fastapi | MIT | | next, react, react-dom | MIT |
| pydantic, pydantic-settings | MIT | | motion | MIT |
| sqlalchemy, alembic | MIT | | zod | MIT |
| psycopg, psycopg-binary | LGPL-3.0-only | | tailwindcss, @tailwindcss/turbopack | MIT |
| uvicorn | BSD-3-Clause | | @fontsource-variable/anek-devanagari | OFL-1.1 |
| argon2-cffi | MIT | | @fontsource/yatra-one | OFL-1.1 |
| langchain-google-genai | MIT | | typescript | Apache-2.0 |
| segno | BSD | | eslint, eslint-config-next | MIT |
| pytest, pytest-cov, mypy, ruff, pip-audit | MIT or Apache-2.0 | | @playwright/test | Apache-2.0 |
| pytest-asyncio | Apache-2.0 | | @axe-core/playwright (tests only) | MPL-2.0 |
| httpx | BSD-3-Clause | | @types/* | MIT |
| langgraph, langgraph-checkpoint-postgres, langchain-core, langchain-anthropic | MIT | | | |
| anthropic | Apache-2.0 | | | |
| onnxruntime, pgvector | MIT | | | |
| tokenizers | Apache-2.0 | | | |
| numpy | BSD-3-Clause and others | | | |
| cryptography | Apache-2.0 or BSD-3-Clause | | | |
| psycopg-pool | LGPL-3.0-only | | | |
| trajcheck (tests only, file in `backend/vendor`) | MIT | | | |

Worth knowing:

- **psycopg (LGPL-3.0)** is used unchanged as a library. That does not affect the licence of this code, but the notice must stay if it is shipped.
- **sharp's libvips (LGPL-3.0-or-later)** comes with Next.js as an optional package for image resizing, which this app does not use.
- Other indirect dependencies are MIT, ISC, BSD, Apache-2.0, MPL-2.0, BlueOak-1.0.0, 0BSD, PSF, CC0-1.0 or CC-BY-4.0 (browser data). None is GPL or AGPL.
- **Search model** `intfloat/multilingual-e5-small`: MIT. Downloaded by `make search-model`, not in this repository.
- Postgres with pgvector (Docker image): PostgreSQL License.

Own work: the dish illustrations (`web/src/components/dish-art.tsx`), the icons (`icons.tsx`) and the bell sound (`web/src/lib/bell.ts`). No pictures or sounds from elsewhere.
