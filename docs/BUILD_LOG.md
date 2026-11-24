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

## 2026-11-13 — Phase 2: availability, time-off, owner settings

**Built**
- `migrations/0003_availability.sql`: operating_hours, shift_rules (single row),
  coverage_requirements, app_settings (semester + deadline), availability_sets,
  availability_blocks, time_off.
- `app/availability/`: pure interval helpers (`intervals.py`), the resolver
  (`service.py`), the paint grid (`static/grid.js` + template), time-off, and the
  owner submission dashboard with approve/deny.
- `app/settings/`: operating hours, shift rules, semester/deadline, and coverage
  CRUD (owner-only).
- Nav: staff get Availability + Time off; owner gets Availability + Settings.
- Seed expanded: operating hours, shift rules, app_settings, 24 coverage rows,
  6 availability sets (emma + hana intentionally left blank), 2 time-off rows.
- Tests: `test_intervals.py` (pure subtract/compress/period) and
  `test_availability.py` (resolver, time-off override, supersede/newest-wins).

**Design notes**
- The grid widget serializes painted cells to a hidden field; the server
  compresses them into blocks. Touch drag uses `elementFromPoint` + `touch-action:none`.
- Resolver = newest active set covering the date, minus whole-day approved
  time-off. See DECISIONS D11–D13.

**Verification** (local, Docker Postgres + browser)
- `pytest` green; resolver spot-checks correct (Carla's Monday window, Gabe's
  approved day-off empty, 6/8 submitted).
- Availability grid painted and submitted on a mobile viewport.

## 2026-11-13 — Phase 3: scheduling engine

**Built**
- `migrations/0004_schedules.sql`: schedules + shifts.
- `app/scheduling/engine.py`: pure CP-SAT solver (candidate shifts, hard
  structural constraints, weighted soft objective: coverage, opener/closer,
  fairness vs. fair-share target, overstaffing, undesirable-shift balance,
  preferred bonus). Deterministic (1 worker + seed), 10s cap.
- `app/scheduling/service.py`: builds inputs from the DB via the Phase 2
  resolver, persists drafts, and handles add/delete/lock, regenerate, publish,
  coverage view, fairness/unfilled summaries, and CSV export.
- Owner Schedule UI: week nav, Generate / Regenerate / Publish, employee×day
  grid, hourly coverage strip (green/amber/red), add/edit/lock shifts, fairness
  panel, gaps-with-reasons, CSV. Staff "My Shifts".
- Added `ortools==9.15.6755` (installs with a cp39 wheel — no 3.12 switch needed).

**What broke / fixed**
- `psycopg-binary` cp39 wheel pinning carried over; OR-Tools 9.15 has a cp39
  arm64 wheel, so the build stays on Python 3.9.

**Verification** (local, Docker Postgres + browser)
- `tests/test_engine.py`: all 8 required invariants pass.
- Generate from seed: OPTIMAL in ~0.6s, 26 shifts; gaps reported with reasons
  where availability is thin (Emma/Hana submitted none; Tue/Thu mornings short).
- Full `pytest` green.

**Note on seed realism**
- Sample availability doesn't fully cover demand, so the demo shows genuine gaps
  and an overloaded Gabe — good material for the Phase 4 AI explanation. Real
  staff availability will change the picture.

## 2026-11-13 — Phase 4: AI layer + real roster import

**Built**
- `migrations/0005_ai.sql`: ai_logs (prompts/responses for debugging).
- `app/ai/`: client wrapper (`is_configured`, `complete`, logging; model default
  `claude-opus-5-5`, override `ANTHROPIC_MODEL`), schedule explainer, note parser.
- Schedule explanation: auto-generated on generate/regenerate when a key is set,
  stored in `schedules.ai_explanation`, shown in an "AI summary" card with a
  manual re-explain button; quiet fallback when no key.
- Note parsing: "Check note for time-off" (HTMX) on My Availability → proposed
  entries → confirm to create time-off requests (never auto-saved).
- Real Luxor roster seeded (23 people, Barista/Kitchen Staff, Abdel = owner) with
  placeholder availability/qualifications/hours (flagged). See DECISIONS D19.
- Added `anthropic==0.125.0`; `ANTHROPIC_MODEL` env override.
- Tests (`test_ai.py`): no-key fallback, explanation, note parsing, privacy-minimal
  payload, ai_logs write — Anthropic SDK mocked.

**Verification** (local)
- Generate on the real 23-person roster: FEASIBLE, 52 shifts, **0 coverage gaps**,
  all 22 staff scheduled, ~8s (solver cap trimmed to 8s to stay under the 10s target).
- AI paths exercised with a mocked client (no key configured here). With no key the
  UI shows the fallback and nothing breaks.

**Still needs the owner**
- Set real can_open/can_close, weekly hour caps, and real availability per person
  (Staff + Availability screens). Verify the reconstructed emails.
- Add `ANTHROPIC_API_KEY` (+ optional `ANTHROPIC_MODEL`) to see the AI features live.

## 2026-11-15 — Phase 5: inventory

**Built**
- `migrations/0006_inventory.sql`: ingredients (+storage_area), menu_items,
  recipes, stock_counts, deliveries, and sales_orders + sales_line_items
  (the sales tables inventory reads from; importer/dashboard are Phase 6).
- `app/inventory/calc.py` (pure math) + `service.py` (DB) + `routes.py`.
- Screens: Ingredients (status badges + add/edit), Recipes (per menu item),
  mobile Count (grouped by storage area), Delivery, Reorder list, Variance report.
- Seed: ~33 menu items, ~33 ingredients, 62 recipe lines, 8 weeks of
  Clover-shaped orders (~2,700 orders / ~4,500 line items, deterministic), and
  stock counts engineered so variance and the reorder list are non-empty.
- Tests (`test_inventory.py`): usage, estimated stock, variance (units + $),
  reorder qty, and status thresholds.

**Design notes**
- Count/delivery model chosen so the recent count lands at a realistic level and
  the count-math gap equals the intended shrinkage (milk + pastries over-used).
- Status 3-tier (reorder / low = ≤ half par / ok); see DECISIONS D20–D21.

**Verification** (local)
- Reorder list: 6 items (Oat Milk, Cream Cheese, Granola, Hazelnut Syrup,
  Avocado, Almond Croissants). Variance top-of-list: Whole Milk ~$60, Croissants
  ~$29, Espresso ~$19, Muffins ~$12 — the "milk and pastries over-used" story.
- Full `pytest` green.

**Still needs the owner**
- Real menu, recipes, and suppliers (spec open question #5) to replace the sample
  inventory; everything else stays the same.

## 2026-11-15 — Phase 6: sales & labor dashboard

**Built**
- `migrations/0007_timesheets.sql`: Sling-shaped timesheets.
- `app/sales/`: `clover.py` + `sling.py` (pure parsers), `calc.py` (labor/food
  math), `service.py` (import + dashboard aggregates + suggest-coverage), `routes.py`.
- Owner dashboard: revenue (today / week / vs. last week), staffing-vs-demand
  grid (over/understaffed), sales-by-hour heatmap, revenue + labor % by hour
  (Chart.js), top items by revenue and quantity, est. food cost %.
- Import page: Clover JSON upload (idempotent by order id) + Sling CSV upload
  (column-mapped, matched by email then name, unmatched reported).
- "Suggest coverage from sales" on the Coverage page → proposed ideal_staff the
  owner applies (loops Module 3 back into Module 1).
- Seed: 8 weeks of timesheets + `scripts/sample_sling.csv`; order volume raised
  so labor % is realistic.
- Tests (`test_sales.py`): Clover parse, Sling parse (+ alternate headers), labor
  hours/cost, pct, staffing flag.

**Verification** (local)
- Dashboard on seed: revenue ~$6.9k/week, labor ~23 %, food cost ~15 %, staffing
  grid green/amber, top item Latte. Suggest-coverage returns per-band proposals.

**Still needs the owner**
- A real Sling timesheet export (open question #6) — drops in via the column map.
- Clover read access / token for the live sync (built after the demo).

## 2026-11-15 — Phase 7: demo polish

**Built**
- Loading states (base.html `js-busy` handler): Generate / Regenerate show
  "Generating…", AI explain shows "Thinking…", imports show "Importing…", and the
  HTMX "Check note" shows a spinner + disables while in flight.
- Owner home is now a landing page: live cards (active staff, week revenue,
  labor %, open gaps next week, items to reorder) each linking into its module,
  plus a Manage quick-links row. `_owner_metrics()` computes them in a few queries.
- Mobile: header/nav wrap (flex-wrap) so the owner's links don't overflow on a
  phone; wide tables already scroll.
- Empty states confirmed across screens (no-schedule, no-sales, empty lists).
- `docs/DEMO.md`: a timed, under-5-minute walkthrough script.

**Verification**
- Owner metrics compute on seed (22 staff, $6,864/wk, 22.8 % labor, 6 to reorder).
- Full `pytest` green — no behavior/schema changes this phase.

This completes Phases 0–7: the prototype is feature-complete per the spec. The
remaining step for a live demo is the deploy (Supabase + Render — owner accounts).

## 2026-11-21 — Step 1: real logins (Monday with Abdel)

**Why now:** Monday is a working session with Abdel on his own data. Real staff names and pay can't sit behind a pick-a-name login on an open link.

**Built**
- One-time email sign-in links (D23): `login_tokens` table (migration 0008), `app/auth/links.py`, `app/mail.py` (SMTP), new sign-in and confirm screens.
- Same answer for any email on the login form; rate limit of 5 links per person per hour.
- Signed-in employee re-checked on every request (deactivated → signed out; role change applies at once).
- Pay rates hidden from staff, including on their own profile.
- Production: pick-a-name login off, secure cookies, correct https links behind the host's proxy.
- Removed the unused Supabase Auth wrapper and its settings.

**Verification**
- 84 tests pass; new tests cover single use, expiry, deactivation, rate limit, the identical answer for unknown emails, the full sign-in flow, pay privacy and immediate sign-out.
- Local run: a link printed to the log opened the "Sign in as Adam El Harouchi" step.

**Still needed to switch it on in production**
- An email sender (SMTP) set on Render, then `FLASK_ENV=production` on the real service.
- Staff emails must be correct; some roster emails were reconstructed from a screenshot (D19).

## 2026-11-21 — Step 1b: open sign-up and Continue with Google

**Decided (with Adam):** Luxor Ops is for the cafe's own team, so anyone can create an account with no owner approval. Google sign-in now; Sign in with Apple later, with the App Store step, because both need the paid Apple Developer account.

**Built**
- Email sign-up: a new email gets a "create your account" link; using it asks for a name and creates a staff account.
- Continue with Google (OpenID Connect, plain HTTPS calls): only a verified Google email is accepted; it signs in an existing team member or creates a staff account.
- New accounts are always staff, never owner. Someone the owner removed cannot sign themselves back up (no link is sent; Google sign-in is refused).
- Migration 0009: sign-up links carry an email instead of an employee.

**Verification**
- 90 tests pass, including email sign-up, Google sign-in and sign-up with the HTTP calls mocked, an unverified Google email refused, a forged sign-in state refused, and removed people locked out.

## 2026-11-21 — Step 1c: super-admin and real mode switched on

**Built**
- An `admin` role (migration 0010) with everything an owner can do, plus **View as**: the admin picks any active team member and sees the app exactly as they do, under a gold "Viewing as … / Back to admin" banner. Staff permissions apply while viewing (no pay, no owner screens).
- The admin role is granted only in the database: sign-up never creates it, and an owner can't change or deactivate it from the Staff screen. If the admin loses access, any "view as" session ends too.
- Adam's account is the admin until Abdel's real email is confirmed on Monday.
- The live app now runs `FLASK_ENV=production`: the pick-a-name login is gone; sign-in is by email link (sent from Gmail as "Luxor Ops") or, once the OAuth client exists, Google.

**Verification**
- 95 tests pass, including View as (staff view, permissions, return), admin-only access, the admin role surviving an owner's edit and deactivation attempt, and sign-up never creating an admin.

## Step 1d: the owner can delete, not just switch off

Abdel asked to clean up the roster and the menu himself. The owner can now delete a staff member outright (with their shifts, availability and timesheets), delete an ingredient (it also leaves every recipe), and add, edit or delete menu items, with price, Clover item ID and an "on the menu" switch. Every delete asks first and says what goes with it. Deactivating stays the gentler choice: it keeps history and stops that email signing up again, while a deleted person could sign up as new. The admin account, your own account and the last owner can't be deleted.

## Step 2 (holiday hours) and step 3 (installable app)

The demo site is on hold so Monday's session with Abdel comes first.

**Holidays and special hours.** Thanksgiving week showed the gap: the scheduler only knew the weekly hours, so it would have staffed Thursday. Settings now has "Holidays & special hours", where the owner closes one date or gives it shorter hours. That date takes over from the weekly hours, the schedule for that week follows it (nobody is needed on a closed day, and shifts fit the shorter hours), and the schedule page shows the week's special hours at the top.

**Installable app.** Luxor Ops can now go on a phone's home screen with the Luxor emblem and open full screen like an app. On iPhone: Safari, Share, Add to Home Screen. On Android: Chrome menu, Install app. With no signal it shows a "No connection" page, not a browser error. Signed-in pages are never stored on the phone.

## Step 5: customer-facing copy rules

In a test the brainstorm chat wrote "average ticket of $8.21" into a post. Sales figures are for the owner, not for customers, so the rule is now enforced in three places. The chat never receives sales figures at all (only idea titles, best sellers and low-stock ingredients), so it has nothing to leak. Asked directly for the average ticket, it now says it doesn't have it and writes the post without numbers. Post drafts get only the item, the time and the owner's offer, and every draft is checked for order counts, averages, ticket sizes, revenue and trend percentages. A draft that breaks the rule is rewritten once and refused if it still does. The owner's own offer ("$1 off lattes") is allowed.

The quietest-day suggestion now compares orders per open hour, not per day. Sunday has shorter hours, so per day it always looked like the quietest day. Per open hour, on the current sample data, the quieter day is Thursday.

## Step 1e: email and password sign-in

Sign-in was email links only: type your email, open the email, tap the link. That's fine on a laptop and clumsy at the counter, and an app installed on the home screen keeps its sign-in apart from the phone's mail app. Now people create an account with name, email and password, sign in with email and password, or tap Continue with Google. Email links remain only for "Forgot password", which also lets a Google user add a password. Passwords are stored as salted hashes, never in plain text. Ten wrong tries for one email pause sign-in for that email for 15 minutes. A wrong password and an unknown email get the same message, so the form doesn't reveal who has an account. The "Prototype" tag is gone from the header.

## Step 3b: the installed app refreshes itself

On the simulator iPhone, the home-screen app kept showing an old page after an update, because an installed web app has no reload button and iOS resumes it where it was. Now any page that comes back after more than 10 minutes away reloads itself, so staff see the latest schedule and the latest version of the app. It skips the reload if something has been typed on the page, so a half-filled availability form is never lost.

## Step 6: the list from the second planning round

After a walk-through on the phone, Adam asked for a batch of changes. All shipped together:

- **A calmer menu.** On desktop there were nine items in one row. Now there are five: Home, Schedule, Team, Inventory and Promotions, each opening a short list. The person's name opens an account menu (Settings, Import sales, View as, Sign out). On the phone, the menu is in sections, and a bottom tab bar (Home, Schedule, Inventory, Team; for staff: Home, Shifts, Availability, Count) makes it feel like an app.
- **Sling import removed**, since Sling is cancelled.
- **Manager role.** A manager can do everything the owner can except see or set pay, make owners, or change the owner's account. Managers are scheduled like staff.
- **Reasons for shift changes.** Once a schedule is published, adding or removing a shift asks why. The person sees the reason on My shifts, and the schedule lists every change since publishing.
- **Shift offers.** Someone who can't work a shift offers it to everyone who could work it (trained for the position, able to open or close if needed, free at that time) or to one coworker. Someone takes it, and the owner or a manager approves before the schedule changes. Everyone involved gets a message.
- **Weekly pay** on the Team menu, owner only: each person's scheduled hours times their rate, the week's total, and the last six weeks.
- **Counting on the phone.** Counts made with no signal are saved on the phone and sent when it's back online. The camera scans product barcodes to jump to the item (owners and managers link a new barcode once). A shelf photo is read by the AI into suggested counts, each marked for the person to check before submitting.
- **Notifications.** Email plus phone alerts (for anyone who turns them on in the home-screen app): schedule published, shift added or removed, shift offers and approvals, and availability reminders a day and three hours before the deadline, sent only to people who haven't submitted.
- **Phone pass.** Every main page was checked at phone width; the staff list became cards on a phone.

## Step 7: fewer pages

- The schedule no longer shows the solver status line.
- The Availability page is gone. The Staff page now shows how many people have submitted availability for next week (and the deadline), a Submitted / Not submitted badge on each person, and the pending time-off requests with Approve / Deny. The old /availability link goes to the Staff page.
- Positions and Coverage are now sections of Settings (Settings#positions, Settings#coverage). The old /positions and /coverage links go there, and adding or removing one returns there too.
- Menu: Team holds Staff & availability, Pay (owner only) and Settings; the separate Availability, Coverage and Positions entries are gone.

## Step 8: coverage rules for several days, cafe or kitchen

- The Coverage form in Settings now has day buttons (tick any; shortcuts for Weekdays, Weekend, Every day) instead of one day at a time.
- "Who it's for": Cafe only (Barista), Kitchen only (Kitchen Staff), or Both. Both adds the same numbers for the cafe and for the kitchen, because the schedule builder fills coverage per position. Other positions (Manager) can still be picked on their own.
- One Add saves a rule for every day and position chosen, and says how many it added. Missing days or an end time before the start are refused with a message.

## Step 9: barcode scanning that works on iPhone, and adding items from a scan

- Why it failed: iPhone Safari has no built-in barcode reader, so the app's fallback reader was decoding a small box in a low-resolution video, which curved can barcodes rarely survive. No item had a barcode linked yet, and there was no Coke item to link to.
- Live scanner: high-resolution camera with continuous focus, scans most of the frame, short "hold it steady" tips, and after 8 seconds points to the photo option.
- New "Take a photo of the barcode instead": the still photo is decoded on the phone; if the bars still can't be read, the AI reads the printed digits, and the answer is used only if the barcode's check digit adds up (a guess is rejected).
- One code per product: the 12-digit UPC and the 13/14-digit EAN/GTIN spellings of the same can (extra leading zeros) match. Tested: a generated Coke can code (049000028911), clean and blurred/tilted, decodes; the reader reports it as 0049000028911, which now matches.
- Unlinked scan: anyone counting can add it as a new item right in the scan sheet (name, counted in, kept in). It appears in the count list straight away with the barcode linked; counts already typed stay. A name already on the list gets the barcode instead of a duplicate. Managers and the owner can still link it to an existing item.

## Step 10: the Diet Coke can, and an XCTest for scanning on iPhone

- What went wrong: the AI read the can's barcode correctly (04965802, four times), but that is a short 8-digit UPC-E, and the check-digit test treated it as an EAN-8, so the right answer was thrown away. The live scanner's JavaScript reader was also weak on small UPC-E codes.
- UPC-E codes are now written out as their 12-digit UPC-A (04965802 → 049000006582) on the phone and the server, and checked after that.
- New reader: zxing-cpp through barcode-detector@3.2.3 (the phone's own reader where it has one, e.g. Android Chrome). Used for the live camera (high resolution, continuous focus, slight zoom so the camera can focus) and for photos (full resolution). html5-qrcode removed. The service worker caches the reader for offline use.
- The barcode photo button now lets you take a photo or pick one from the library (it used to force the camera).
- ios-tests/: an Xcode UI test (XCTest) that drives Safari on the iPhone Simulator: count page → Scan barcode → photo of the barcode → picks a generated Diet Coke UPC-E photo → expects "Read barcode 049000006582". Run with ios-tests/run.sh (Safari on the Simulator must be signed in to the site). Passed; the photo was decoded on the phone, without the AI. The live camera can't be tested on the Simulator (no camera).

## Step 11: Luxor's own look, instead of a generic app look

- Why: the app read as AI-made: cream background with soft white cards, a grid of stat tiles, tiny spaced-out gold labels above headings, "See report →" links, and three-part tagline sentences.
- Now it follows luxorcafee.com: black (#0D0D0D) page, charcoal (#1A1A1A) cards, one gold (#BC8D53, dark text on gold buttons like the site's "Order online"), Prata headings, the phone's own font, 10px corners, no shadows. Done in the base layout by remapping Tailwind's slate/indigo/green/red/amber scales for a dark page, so every screen follows; the header and menus were adjusted for the flipped greys. Availability grid and offline page recolored to match.
- Home is rebuilt around what needs attention today ("Tuesday, Nov 24 / 2 things need you", then one row each: open shifts, swaps to approve, time-off requests, items to reorder, people missing availability) plus four shortcuts. Staff get the same layout with their own shortcuts.
- Wording: removed the small uppercase labels and text arrows, shortened intro lines on Promotions, Count, Reorder, Variance, Recipes, Swaps and View as.
- Checked at phone and desktop size and on the iPhone Simulator; 142 tests pass.

## Step 12: counting things from a photo that aren't on the stock list, and locking the Supabase API

- Count from photo now also counts what it sees that isn't on the stock list (e.g. "Sprite 12 oz can, 9"), instead of just naming it. Each one shows under the photo message with its name, count, unit and where it's kept, all editable, and an Add button. Add puts it on the stock list and into this count with the number filled in; a name already on the list is reused, not duplicated. Items the AI names that don't match the list now land here too instead of being dropped.
- Adding an item from the count screen no longer needs a barcode (same route as adding from a scan).
- migrations/0017_lock_down_supabase_api.sql: RLS on for every table with no policies, and all grants removed from Supabase's anon and authenticated roles (now and for future tables), so the public API keys can't read or change anything. The app connects as postgres and isn't affected. Also fixes the advisor warning on set_updated_at's search_path. Dry-run in a rolled-back transaction: API roles left with 0 grants, app queries still work.
- Checked on the count page at phone size with the AI answer stubbed; 144 tests pass.
