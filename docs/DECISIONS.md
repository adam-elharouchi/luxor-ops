# Decisions

One short entry per significant decision: what was decided, alternatives, why.

---

### D1 — Constraint solver (not an LLM) for schedule assignment
**Decided:** The actual shift assignment is done by Google OR-Tools CP-SAT, not by the Claude API.
**Alternatives:** Ask an LLM to produce the schedule directly.
**Why:** LLMs are unreliable at satisfying many hard constraints at once (no double-booking, exact coverage, hour caps) and cannot prove a schedule is valid. A solver guarantees every hard rule holds and is deterministic (same inputs → same output). The AI layer sits on top for language tasks only (note parsing, explanation). *(Engine built in Phase 3; recorded here up front because it shapes the architecture.)*

### D2 — Server-rendered Jinja + HTMX, not a SPA
**Decided:** Server-rendered templates with HTMX for interactivity; Tailwind via CDN.
**Alternatives:** React/Vue single-page app with a JSON API.
**Why:** Smaller surface area, mobile-first out of the box, no build pipeline to explain or maintain for a prototype. Staff use phones; fast first paint matters. Matches the "every part can be explained and defended" goal.

### D3 — Raw SQL via psycopg, not an ORM
**Decided:** Data layer is explicit SQL through psycopg 3 with a thin helper (`app/db.py`). Schema lives in committed `.sql` migrations.
**Alternatives:** SQLAlchemy ORM / Core; Supabase client library for all reads/writes.
**Why:** The spec commits SQL migrations to the repo and values explainability. Explicit SQL keeps the schema and the queries in one readable place, avoids ORM session/lazy-load surprises, and keeps the scheduling engine fed by plain dicts (no ORM objects leaking into the pure solver function). Trade-off: more boilerplate for CRUD, accepted for transparency.

### D4 — Plain numbered SQL migrations + a tiny runner
**Decided:** `migrations/NNNN_*.sql` applied in order by `migrations/apply.py`, tracked in a `schema_migrations` table.
**Alternatives:** Alembic; the Supabase CLI migration system.
**Why:** No extra framework or the Supabase CLI to install. The same `.sql` files paste directly into the Supabase SQL editor, which is useful when the owner only has dashboard access. The runner applies each file once inside a transaction and records it.

### D5 — Local dev targets Postgres (Docker), production targets Supabase
**Decided:** Same engine (PostgreSQL) everywhere; `DATABASE_URL` is the only thing that changes. Local verification uses a throwaway Docker Postgres; production uses the Supabase pooler URI.
**Alternatives:** SQLite locally.
**Why:** SQLite diverges from Postgres on uuid, `jsonb`, triggers and `on conflict` — exactly the features this schema uses. Keeping Postgres local avoids "works locally, breaks on Supabase".

### D6 — Python 3.12 is the target; local build currently runs 3.9
**Decided:** Code is written to run on 3.9+ and is deployed on 3.12 (Render `PYTHON_VERSION=3.12.7`).
**Alternatives:** Block Phase 0 on installing 3.12 locally.
**Why:** The build machine has no 3.12 and no Homebrew/pyenv to install it cleanly. Nothing in Phase 0 needs 3.12-only syntax, so we proceed and upgrade the local interpreter later (then recreate the venv). OR-Tools (Phase 3) supports 3.9 as well, so this does not block the demo path.
