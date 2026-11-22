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

### D7 — Supabase for identity + email only; the app owns the session and roles
**Decided:** Magic-link login is verified server-side against Supabase (GoTrue); the app then stores the employee in its own signed Flask session and discards Supabase's tokens. **Role** (`owner`/`staff`) is read from the `employees` row, not from Supabase.
**Alternatives:** Client-side `supabase-js` with Supabase sessions; Supabase roles/RLS as the source of truth.
**Why:** Keeps the app fully server-rendered (D2) — no JS SDK in the browser — and keeps role an app-domain fact the owner controls. The app talks to Postgres directly, so it has no need to keep Supabase tokens.

### D8 — Development login bypass, hard-disabled in production
**Decided:** When `FLASK_ENV=development` **and** Supabase is not configured, `/login` offers "sign in as" an existing employee (no email). In `production` it is always off.
**Alternatives:** Require Supabase email for every login, including local dev.
**Why:** Supabase's built-in email is rate-limited/test-only. The bypass lets Phase 1 be built, tested, and demoed without email, and is a safe demo fallback. A test asserts it is off in production.

### D9 — Owner-invite accounts, not self-signup
**Decided:** The owner creates employee rows (name + email). First login binds `auth_user_id` by matching email; an unknown email is denied. First owner comes from the seed (or an `OWNER_EMAIL` for real data).
**Why:** A cafe roster is a closed list — the owner decides who exists.

### D10 — Lightweight CSRF, no Flask-WTF
**Decided:** A per-session CSRF token checked by a `before_request` guard on all mutating methods; forms post it as a hidden `_csrf` field.
**Alternatives:** Flask-WTF (WTForms + CSRF).
**Why:** Minimal, explainable, no extra framework for the prototype's simple forms. `qualifications` is modelled as its own 1:1 table (per the spec's data model) rather than two columns on `employees`.

### D11 — A vanilla-JS paint grid is the only client-side code
**Decided:** The availability grid (7 days × 30-min slots) is painted with a small vanilla-JS widget (`app/static/grid.js`): a brush (Available / Preferred / Clear) and pointer events for tap-and-drag, including touch via `elementFromPoint`. On submit the grid is serialized to a hidden field, and the **server compresses contiguous same-state slots into `availability_blocks`** (ranges, not per-slot rows).
**Alternatives:** A checkbox per slot (no JS, but unusable on a phone); a JS framework.
**Why:** Painting a grid by touch is the one genuinely interactive thing in the app and can't be done with HTML forms alone. Everything else stays server-rendered + HTMX. Storing ranges keeps the schema small and matches the data model.

### D12 — Availability resolves at read time; time-off is whole-day
**Decided:** `resolve_availability(employee_id, date)` returns the blocks of the **newest active set covering that date**, minus approved time-off. Submitting a new set marks fully-covered older sets `superseded`; partial overlaps are decided by recency at read time (no range-splitting). Approved time-off is applied at **day granularity**.
**Alternatives:** Physically split/supersede overlapping sets by date range; subtract partial-day time-off in the resolver.
**Why:** Read-time resolution is simpler and always correct for "newest wins." Whole-day time-off avoids timezone pitfalls (timestamptz vs. local date) for the prototype; the pure `subtract_intervals` helper is kept and tested for finer logic later. This function is the contract the Phase 3 engine consumes.

### D13 — A weekly pattern + a period range
**Decided:** The grid captures a recurring **weekly** pattern; `period_type` (weekly/monthly/semester) only sets the set's `effective_from`/`effective_to`. Semester dates come from `app_settings`. `day_of_week` is 0=Monday..6=Sunday (matches Python `date.weekday()` and Monday week starts).
**Why:** Matches the data model (`availability_blocks` are per-weekday; sets carry date ranges) and keeps one grid UI for all three period options.

### D14 — Candidate-shift CP-SAT formulation, pure engine behind a DB adapter
**Decided:** `scheduling/engine.py` is a pure function. It generates candidate shifts (per employee/day/position, every start on the slot grid, every length min→max, fully inside an available window) as booleans, accounts coverage on the 30-min grid, and minimizes a weighted soft objective. `scheduling/service.py` builds inputs from the DB (via the Phase 2 resolver) and persists the result.
**Alternatives:** Assign per-slot directly; mix DB access into the solver.
**Why:** Candidate shifts give real, contiguous shifts (not scattered slots) and keep the model compact (~hundreds–low-thousands of vars; the seed solves in <1s). A pure engine is unit-testable (the 8 required invariants) and matches the spec.

### D15 — Coverage and opener/closer are very-high-weight *soft* constraints
**Decided:** The only hard constraints are structural (≤1 shift/day, max hours, max days, rest, locked shifts). `min_staff` coverage and opener/closer are soft with very high weight; `ideal_staff`, hours-fairness, overstaffing, undesirable-shift balance and the preferred bonus follow in a clear weight hierarchy.
**Alternatives:** Hard min-coverage / opener-closer constraints.
**Why:** An empty assignment always satisfies the hard constraints, so the model is never INFEASIBLE — the engine always returns the best partial schedule plus a plain list of gaps and reasons ("never fail silently"). Where coverage/opener/closer *are* satisfiable, the huge weight makes the solver satisfy them, so the invariants still hold.

### D16 — Deterministic solve
**Decided:** `num_search_workers=1`, a fixed `random_seed`, deterministic model construction (sorted employees/candidates), and a 10-second cap.
**Why:** The same inputs produce the same schedule — the core property the spec wants us to defend versus an LLM. The cap guarantees a feasible answer even when optimality isn't proven in time.

### D17 — Edits via click-to-edit/add → locked; regenerate keeps locked
**Decided:** Owners add or edit shifts through controls (add-shift form, delete, lock toggle); any manual shift is `locked` + `source='manual'`. Regenerate re-solves everything except locked shifts. Full drag-and-drop is deferred to Phase 7 polish.
**Why:** Delivers the spec's edit→lock→regenerate outcome reliably without a large drag-drop JS surface. Auto-scheduling targets active `role='staff'`; the owner is excluded from auto-assignment.

### D18 — AI layer: optional, privacy-minimal, logged; assignment stays deterministic
**Decided:** Two optional Claude-API features gated on `ANTHROPIC_API_KEY` — schedule explanation (auto-generated on generate/regenerate, stored in `schedules.ai_explanation`) and availability-note parsing (proposed time-off the staffer confirms; never auto-saved). The app works fully without a key (quiet fallbacks). Model defaults to `claude-opus-5-5`, overridable via `ANTHROPIC_MODEL`. Every call is wrapped (never breaks the request) and logged to `ai_logs`. Payloads are privacy-minimal: explanation sends **first names + numbers only** (no emails, phones, or pay); parsing sends the note + dates.
**Alternatives:** Let the AI assign shifts; auto-apply parsed notes; send full employee records.
**Why:** The solver stays the source of truth and the demo bar ("explanation under each schedule"). Confirm-before-save and minimal payloads respect staff privacy. Logging makes the AI debuggable.

### D19 — Real Luxor roster imported; missing fields are flagged placeholders
**Decided:** The seed is the real Luxor team (names, emails, phones, Barista/Kitchen Staff positions, Abdel Hassan as owner) from the Sling export. Fields the export doesn't contain — who can open/close, weekly hour caps, and availability — are generated placeholders (clearly labelled) so the scheduler produces a realistic demo immediately.
**Why:** Lets the demo run on the real team now; the owner corrects open/close, hours, and real availability on the Staff/Availability screens. (Truncated emails were reconstructed to their likely full form and should be verified before enabling real magic-link email login.)

### D20 — Inventory math is pure and tested; sales tables created now
**Decided:** The inventory formulas (estimated stock, expected usage, variance, reorder) live in `app/inventory/calc.py` as pure functions (tested), with `service.py` as the DB adapter — same pattern as the engine and resolver. Because usage is computed from **sales line items**, Phase 5 creates `sales_orders` + `sales_line_items` now and seeds 8 weeks of Clover-shaped orders; Phase 6 adds the Clover importer and dashboard on the same tables.
**Alternatives:** Defer sales tables to Phase 6 and store a pre-aggregated "units sold"; put the math in SQL only.
**Why:** The spec's usage/variance math genuinely needs per-item sales, so the tables have to exist for inventory to work — building them here avoids rework and keeps the formulas unit-testable.

### D21 — Status thresholds, a count baseline, and a `storage_area` field
**Decided:** Status is three tiers: `reorder` (est ≤ reorder point), `low` (est ≤ half of par), else `ok`; `needs_count` when no count exists. `estimated_stock` needs one count; `variance` needs two consecutive counts (expected = prev count + deliveries between − usage between, minus the recent count; positive = shrinkage). Added `storage_area` to `ingredients` so the mobile Count screen groups by area. Counts and deliveries are staff-accessible; ingredients/recipes/reorder/variance are owner-only. Modifiers (oat-milk swap, extra shot) deferred.
**Why:** "Below par = low" flags everything; half-of-par is a useful warning band. The count/variance model matches the spec's formulas and the Count screen's grouping. Menu, ingredients, recipes and the counts-with-built-in-variance are **sample data** — the owner's real menu/recipes/suppliers replace them (spec open question #5).

### D22 — Shape-first importers; dashboard computed server-side; Chart.js for charts
**Decided:** The Clover importer is a pure `parse_clover_orders(json)` over the Clover REST order shape (orders → lineItems.elements), upserting by `clover_order_id`; the Sling importer is a CSV parser with a `SLING_COLUMN_MAP` config and matches staff by email then name. The dashboard aggregates (revenue, labor % = timesheet hours × rate ÷ revenue, over/understaffed = staff-on-clock vs orders × a configurable ratio, food cost %, top items, heatmaps) are computed server-side from a few queries; Chart.js (CDN, pinned) draws the revenue/labor-by-hour chart, CSS grids draw the heatmaps. Live Clover API is deferred (token entered by the owner, stored encrypted, never logged).
**Alternatives:** Parse Clover/Sling inline in routes; build the live API now; render charts server-side only.
**Why:** Pure, shape-first/config-mapped parsers make the live-API and real-CSV swaps a new data source, not a rewrite (the spec's explicit goal). Keeping aggregation in the DB adapter and the formulas in `calc.py` keeps them testable. "Suggest coverage from sales" writes proposed `ideal_staff` back to `coverage_requirements` for the owner to apply, closing the loop into scheduling.

### D23 — Real logins: the app sends its own one-time sign-in links
**Decided:** Owner and staff sign in with a one-time link the app emails itself over SMTP (any provider: Brevo, Gmail with an app password). A link holds a random token, stored only as a SHA-256 hash; it works once, for 20 minutes, only for an active employee, and at most 5 can be requested per person per hour. Opening the link shows a "Sign in as …" button and only that button uses it up, because email scanners open links automatically. The login form gives the same answer for any email, so it never reveals who works at the cafe. The signed-in employee is re-checked on every request, so removing someone or changing their role applies at once. Pay rates are owner-only (staff no longer see their own). In production the pick-a-name login is off and cookies are `Secure` + `SameSite=Lax`; outside production the link is written to the server log so it can be tested without email.
**Alternatives:** Supabase Auth magic links (as first planned); passwords.
**Why:** Supabase's sender allows only a few emails an hour on the free plan, its magic link only reaches people who already have a Supabase account, and its email templates need configuring per environment. Sending our own links removes a dependency and a set of secrets, works the same on the demo site and the real app, and uses the same email sender the availability reminders and "schedule published" notices will need. No passwords for part-time staff to forget or reuse.
