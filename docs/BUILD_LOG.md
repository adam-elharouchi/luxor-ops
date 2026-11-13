# Build Log

Dated entries: what was built, what broke, how it was fixed.

---

## 2026-11-13 — Phase 0: foundation

**Built**
- Flask app factory (`app/__init__.py`) with a `main` blueprint; empty
  `scheduling` / `inventory` / `sales` packages reserved for later phases.
- `app/db.py`: psycopg 3 connection pool + thin query/ping helpers (raw SQL, no ORM).
- `app/config.py`: 12-factor config read from the environment after `.env` loads.
- Landing page (`/`) that proves the DB connection and lists seeded staff;
  `/healthz` JSON probe.
- Migration system: `migrations/0001_init.sql` (locations + employees + shared
  `set_updated_at` trigger) and `migrations/apply.py` (ordered, transactional,
  tracked in `schema_migrations`).
- `scripts/seed.py`: idempotent sample data (1 location, 9 staff) with `--reset`.
- Deploy config: `render.yaml` (Python 3.12 in prod), `requirements.txt`,
  `wsgi.py`, `.env.example`, `.gitignore`.

**Environment notes**
- Build machine has Python 3.9.6 only (no 3.12/3.11, no Homebrew/pyenv). Code is
  3.9-compatible; Render runs 3.12. See DECISIONS.md D6.
- Docker installed; used a throwaway Postgres container for local verification.

**Verification** (local, Docker Postgres 16)
- `python migrations/apply.py` → applied `0001_init.sql`; re-run reports 0 pending.
- `python scripts/seed.py` → 9 employees; re-run stays at 9 (idempotent).
- `gunicorn wsgi:app` boots clean; `/healthz` → `{"db": true, "status": "ok"}`;
  `/` renders "Database connected" and the seeded roster.

**Still needs the owner / next steps**
- Create a Supabase project and paste the pooler `DATABASE_URL` into `.env`
  (and into Render env vars) to make the deployed URL load against a real DB.
- Create the Render service from `render.yaml`.
