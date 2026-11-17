# Luxor Ops — 5-minute demo script

The story: AI changes a small business in two ways. **Processes** (run the cafe
with less effort and waste: scheduling and inventory) and **growth** (bring in
more sales: promotion ideas). Both run off the same data.

## Before you start
- Open https://luxor-ops.onrender.com a few minutes early. The free server
  sleeps when idle and takes up to a minute to wake.
- Enter the access code (Render dashboard → luxor-ops → Environment →
  `DEMO_ACCESS_CODE`).
- "Generate" takes 15–30 seconds on the hosted site. Say so before you click.
- Running locally instead: `source .venv/bin/activate && python wsgi.py`.

## The walkthrough (~5 min)

**0:00 — Sign in as the owner.** Pick **Abdel Hassan — owner**. The home page
shows the two process problems at a glance: schedule gaps and items to reorder.

**0:30 — Processes 1: the schedule.** **Schedule → Regenerate.** The solver
returns a full week. Point out:
- the staff × day grid and the coverage strip (green = fully staffed),
- the fairness table (hours against each person's target),
- the **AI summary**: a plain-English read of the week. The solver decided the
  schedule; the AI only explains it.

Add a shift by hand → it locks → **Regenerate** solves around it.

**1:45 — Where the inputs come from.** **Availability**: who has submitted, and
time-off requests. Staff do this on their phones.

**2:15 — Processes 2: inventory.** **Inventory → Reorder**: six ingredients
below their reorder point, with order quantities. Then **Variance**: where
stock went missing between counts. *"Every sale draws down ingredients through
the recipes, so nobody has to track usage."*

**3:15 — Growth: promotion ideas.** **Promotions.** Three suggestions, each
with the numbers behind it: the weekday 4–7pm lull, the quiet Sunday, an item
selling below its usual pace. Show **Held back because of stock**: it will not
promote Hazelnut Latte while the syrup is low. *"That check only works because
the inventory side is running."* Type an offer (e.g. `$1 off any Latte`) and
click **Draft the post** for a caption and an in-store sign.

**4:30 — Close.** Same data, two jobs. Rules and numbers make the decisions;
AI does the language. Sales and stock here are sample data in Clover's format;
the roster is real. Next step: a real Clover export and one real week.

## If something goes wrong
- "Application loading" page: the server is waking. Wait and reload.
- No AI summary or post: Google's free tier was busy. Click **Explain this
  schedule** or **Draft the post** again; everything else works without it.
