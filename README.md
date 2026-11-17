# Luxor Ops

One place for Luxor Cafe's operations: AI-assisted staff scheduling, ingredient-level
inventory, and promotion ideas drawn from the same data. Working prototype. See `LUXOR OPS SPEC.md`
for the full spec and `docs/` for decisions and the build log.

## Stack
Python 3.12 (Flask, app-factory + blueprints) · PostgreSQL (Supabase) · raw SQL
migrations · Supabase Auth (Phase 1) · Jinja + HTMX + Tailwind (CDN) · OR-Tools
CP-SAT (Phase 3) · Claude API (Phase 4) · Chart.js (Phase 6) · deployed on Render.

## Local setup

```bash
# 1. Create a virtualenv and install deps
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# edit .env: set DATABASE_URL and SECRET_KEY
#   SECRET_KEY:  python -c "import secrets; print(secrets.token_hex(32))"

# 3. Create the schema and seed sample data
python migrations/apply.py
python scripts/seed.py

# 4. Run
python wsgi.py          # http://127.0.0.1:5000
```

Open `/` for the status + staff page, or `/healthz` for a JSON probe.

### A local database with Docker
```bash
docker run --name luxor-pg -e POSTGRES_USER=luxor -e POSTGRES_PASSWORD=luxor \
  -e POSTGRES_DB=luxor -p 5432:5432 -d postgres:16
# then in .env:
# DATABASE_URL=postgresql://luxor:luxor@localhost:5432/luxor
```

## Tests
```bash
pip install -r requirements-dev.txt
pytest -q
```
Database-backed tests skip automatically when `DATABASE_URL` is unreachable.

## Auth (Phase 1)
Login is a Supabase magic link, verified server-side; the app keeps its own
session and reads roles from the `employees` table. Accounts are invite-only
(the owner adds staff by email first). When Supabase is **not** configured in
development, a dev-login lets you sign in as any employee without email — this is
hard-disabled in production. Supabase setup (email template + redirect URLs) is
documented when you provision the project.

## Deploy (Render + Supabase)
1. Create a free **Supabase** project. Copy the **Transaction pooler** connection
   string (Project Settings → Database) — that is your `DATABASE_URL`.
2. Apply migrations against it: set `DATABASE_URL` in `.env`, run
   `python migrations/apply.py` (or paste `migrations/*.sql` into the Supabase SQL
   editor). Optionally run `python scripts/seed.py`.
3. Create a **Render** service from `render.yaml` (New → Blueprint). Set
   `DATABASE_URL` in the dashboard; `SECRET_KEY` is generated.
   - On the free plan, migrations are applied manually (step 2); `preDeployCommand`
     in `render.yaml` only runs on paid instance types.

## Layout
```
app/            Flask app: factory, config, db helper, blueprints, templates
  main/         status + staff pages, /healthz
  scheduling/   CP-SAT engine (Phase 3)
  inventory/    (Phase 5)
  sales/        (Phase 6)
migrations/     numbered .sql + apply.py runner
scripts/        seed.py
docs/           DECISIONS.md, BUILD_LOG.md
tests/          pytest (engine + inventory math), from Phase 3
```

## Build phases
0 foundation (this) · 1 auth + employees · 2 availability + settings ·
3 scheduling engine · 4 AI layer · 5 inventory · 6 sales/labor dashboard · 7 demo polish.
