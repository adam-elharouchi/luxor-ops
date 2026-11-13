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

## 2026-11-13 — Phase 1: auth, roles, people management

**Built**
- `app/auth/`: magic-link login verified server-side against Supabase (GoTrue),
  a dev-login bypass (dev + no Supabase only), `/auth/callback`, `/logout`,
  `login_required` / `owner_required`, and the app's own signed session.
- `app/security.py`: per-session CSRF guard on all mutating requests.
- `app/people/`: owner-only staff management (add / edit / deactivate, assign
  positions, set can_open/can_close) and position management.
- Role-aware home: owner dashboard vs. staff "My profile"; role-aware nav.
- `migrations/0002_people.sql`: positions, employee_positions, qualifications.
- Seed expanded: 2 positions, assignments, 3 can_open / 4 can_close.
- Tests (`tests/`): dev-auth gating (incl. off-in-production) + role gating.
- Added `requests` (runtime) and `requirements-dev.txt` (pytest).

**What broke / fixed**
- psycopg 3 sends Python `str` as `text`, which won't compare against a `uuid`
  column ("operator does not exist: uuid = text"). Fixed with explicit `%s::uuid`
  casts wherever a URL/form string meets a uuid column.
- `psycopg-binary==3.2.3` has no cp39 wheel; pinned to 3.2.4.

**Verification** (local, Docker Postgres + browser)
- `pytest` → 7 passed. Anonymous → redirected to /login. Owner → dashboard +
  staff/positions management. Staff → profile with restricted nav. Staff hitting
  `/staff` → 403.

**Still needs the owner**
- Real staff roster + who can open/close + max/min hours (type into the Staff
  screen, or send a list to seed).
- Supabase project + email template for the production magic-link path.
