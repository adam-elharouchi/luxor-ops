# Luxor Ops — 5-minute demo script

A timed walkthrough that tells the spec's core story: **one sales event drives
everything** — scheduling, inventory, and the sales/labor dashboard all run off
the same data.

## Before you start
```bash
source .venv/bin/activate
python scripts/seed.py --reset     # clean, compelling demo state
python wsgi.py                     # http://127.0.0.1:5000
```
Sign-in uses **dev-login** (no email) since Supabase isn't configured locally.
(Optional: set `ANTHROPIC_API_KEY` in `.env` to light up the AI explanation.)

## The walkthrough (~5 min)

**0:00 — Sign in as the owner.** `/login` → pick **Abdel Hassan — owner**.
Land on the **home dashboard**: active staff, this week's revenue, labor %,
open gaps, items to reorder — the whole business on one screen. *"Everything you're
about to see is linked."*

**0:40 — Generate a schedule.** Nav → **Schedule** → **Generate**. In ~8 seconds
the CP-SAT solver returns a full week. Point out:
- the employee×day grid and the **coverage strip** (green/amber/red),
- the **fairness panel** (hours vs. target; who's over),
- **gaps with plain-English reasons** ("Tue 07:00 — not enough available staff"),
- *(with an API key)* the **AI summary** explaining the week in 3–5 sentences.
Edit a shift → it locks → **Regenerate** solves around it. **Publish**.

**1:50 — Availability (the input side).** Nav → **Availability**: who has/hasn't
submitted for the week, and time-off approvals. Mention staff paint their
availability on their phone (show **My Availability** later).

**2:20 — Inventory.** Nav → **Inventory** → **Variance**: *"Where's money leaking?"*
Whole Milk ~$60, Croissants ~$29 — milk and pastries over-used. Then **Reorder**:
six ingredients below reorder point with suggested order quantities. *"Sales drew
these down automatically through the recipes."*

**3:20 — Dashboard (sales & labor).** Nav → **Dashboard**: revenue vs. last week,
**labor % of revenue (~23%)**, the **staffing-vs-demand** grid (over/understaffed
hours), the sales-by-hour heatmap, revenue + labor % chart, and top items.

**4:00 — Close the loop.** **Settings → Coverage → Suggest from sales**: proposed
ideal staffing computed from real order volume, applied back into the scheduler.
*"The sales data just tuned next week's schedule."*

**4:30 — The staff phone view.** Sign out → sign in as any staff member (e.g.
**Aisha Haddad**). Show **My Shifts** and the tap-and-drag **My Availability**
grid on a narrow window — this is what the team uses.

**5:00 — Wrap.** One sales event → ingredient draw-down, staffing needs, and
labor cost. Deterministic scheduling (not an LLM); AI only explains and parses.

## Import demo (optional)
- **Dashboard → Import data → Sling CSV**: upload `scripts/sample_sling.csv`
  (8 timesheets, matched by email).
- **Clover JSON**: any Clover REST order export; re-importing is idempotent.

## Notes for the owner
Sample menu/recipes and generated availability/hours are placeholders. Real data
slots in via the Staff/Availability screens and the importers; see the "Still
needs the owner" entries in `docs/BUILD_LOG.md`.
