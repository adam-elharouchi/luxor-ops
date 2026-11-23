# Luxor Ops: the business overview

*What it is, why it exists, how it changes the way Luxor Cafe runs, and the thinking behind it. No technical detail; see the rest of `docs/` for that.*

Live prototype: https://luxor-ops-sopv.onrender.com (sign in as "Abdel Hassan — owner").

---

## 1. In one paragraph

Luxor Ops is one place where Luxor Cafe's owner runs staffing and stock, and finds ways to bring in more business. Today the cafe takes payments in Clover, builds the staff schedule by hand in Sling, and has no inventory system at all. None of these share information. Luxor Ops connects them around one simple idea: **every sale the cafe already records should drive everything downstream**, from what to restock to how many people to schedule to which quiet hours need a promotion. It is built as two examples of how AI can change a small business: one that makes the business **run better** (processes) and one that helps it **grow** (growth).

---

## 2. The problem

Luxor Cafe is a small independent cafe in Cambridge, Massachusetts, with one owner and a team of part-time staff. Its operations run on three disconnected things:

| Area | Today | What breaks |
|---|---|---|
| Sales and payments | Clover POS | Sales data never reaches scheduling or stock |
| Scheduling | Sling, built by hand every week | The owner's most time-consuming task; fairness rests on memory |
| Inventory | Nothing | No stock tracking, no view of waste, reorders by guesswork |

The consequences are familiar to any small hospitality business:

- **The owner's time goes to admin.** Rebuilding the schedule every week from texts and memory is the single biggest time drain.
- **Staffing doesn't follow demand.** Nobody can easily see which hours are busy and which are quiet, so the schedule is built on habit.
- **Fairness is hard to prove.** Who has worked the most closes or weekends lives in the owner's head.
- **Stock runs out or goes to waste.** With no record of usage, items run out before anyone notices, safety stock is guessed, and loss (spills, over-pouring, spoilage) is invisible.
- **Growth ideas are instinct only.** Promotions aren't aimed at the hours or items that need them.

---

## 3. How I approached it (my thinking process)

1. **Started from the owner's pain, not the technology.** The first conversation made clear that scheduling was the most time-consuming task, inventory didn't exist, and sales reporting was already handled by Clover.

2. **Broke the problem down with two lenses.** Talking it through with friends and my brother who work in consulting, and reading around, I kept seeing the same split: AI transformation lands in two different places.
   - **AI for processes:** make the business *run* better. Less effort, less waste, fewer mistakes in the work that happens every week regardless of growth. For Luxor: staffing, scheduling, stock and reordering.
   - **AI for growth:** help the business *grow*. More customers, more sales. For Luxor: knowing where and when a promotion would help, and making it easy to run one.

   Rather than building one big tool, I built **one working example of each**, on the same data.

3. **Found the hinge.** The data Luxor needs already exists: every sale is recorded in Clover. Connect it once, and a single sale tells you which ingredients were used, how busy each hour is, and which items and times are slow. Both examples are built on that one flow.

4. **Narrowed the scope.** An early version also had a sales-and-labor dashboard. I cut it: Clover already does sales reporting, and showing it again made the tool feel like it was doing everything and solving nothing. The focus is now **staff and scheduling, inventory and restocking** (processes), plus **promotions** (growth).

5. **Picked the growth example to fit Luxor.** I considered an automatically updated online menu, but Luxor's website is built and controlled by a third party, so there is no access to it. A promotion suggester works with data Luxor already owns and helps directly.

6. **Set rules for where AI belongs** (section 7) so the owner can trust what the tool says.

---

## 4. Who uses it

- **The owner** sets the rules once (opening hours, how many people each part of the day needs, who can open and close), generates and publishes the schedule, approves time off, sees what to reorder and where stock goes missing, and picks promotions.
- **Staff** use their phones to paint the hours they can work, request time off, see their published shifts, and record stock counts and deliveries.

---

## 5. The business processes: before and after

### 5.1 Staff availability and time off

**Before.** Staff text the owner when they can work, often scattered across messages. Time-off requests arrive the same way and are easy to lose.

**After.**
- Each staff member opens the app on their phone and paints the hours they can work on a weekly grid, marking some as *preferred*. They choose whether it applies to this week, this month or the whole semester, so a stable availability doesn't have to be re-entered every week.
- They can add a note in plain words ("no Tuesdays after 3pm during finals, Dec 8–19") and AI turns it into specific dates for them to confirm.
- Time off is requested in the app; the owner approves or declines it in one place.
- The owner sees at a glance who has and hasn't submitted for next week.

### 5.2 Building the weekly schedule

**Before.** Every week the owner collects availability from messages and memory, builds the week by hand in Sling, patches gaps and swaps as they come up, and starts from zero again the next week. The rules (who can open, who can close, rest between shifts, maximum hours) exist only in the owner's head.

**After.**
1. The owner sets coverage needs once: how many staff each part of each day needs, as a minimum and an ideal.
2. One click builds the whole week. A scheduling engine works out the best assignment that respects every hard rule:
   - nobody is scheduled outside their availability or approved time off;
   - nobody goes over their maximum hours or days;
   - there's enough rest between a late close and an early open;
   - only qualified people open and close.
3. It then balances the soft goals: fill every hour to the ideal level, spread hours fairly against each person's fair share, rotate the unpopular shifts (opens, closes, weekends) using the last four weeks of history, and favor people's preferred hours.
4. If an hour can't be covered, the schedule says so plainly ("Tuesday 7:00, not enough available staff who can open") instead of failing silently.
5. The owner reviews it, with a colour-coded coverage strip per hour, a fairness table, and a short plain-English summary written by AI (who is over target and why, and one suggestion such as hiring someone who can open).
6. Any shift the owner edits is locked; regenerating rebuilds everything else around it.
7. The owner publishes, and staff see their shifts on their phones.

The schedule is decided by rules, not by AI, so the same inputs always give the same week and every rule is guaranteed. AI only explains the result.

### 5.3 Inventory and restocking

**Before.** Deliveries arrive with no record. Sales go through Clover, unconnected to stock. The owner checks shelves by eye and reorders on instinct. Waste is never measured.

**After.**
1. **Recipes link sales to stock.** Each menu item has a recipe: a latte uses so much espresso and so much milk. Every sale therefore draws the right ingredients down automatically, so the app always has an estimate of what's on the shelves.
2. **Deliveries are logged** when they arrive, adding back to stock.
3. **Reorder list.** Every ingredient has a par level (what you want on hand) and a reorder point. Anything at or below its reorder point appears on the reorder list, with the quantity needed to bring it back to par and the supplier to order from.
4. **Counts reveal loss.** Staff do quick stock counts on their phones, area by area. Because the app knows what *should* be there (last count, plus deliveries, minus what was sold), the gap between expected and counted is the **variance**: stock that went missing through waste, spills, over-pouring or theft, shown in units and in dollars. For the first time the owner can see where money leaks.

### 5.4 Promotions (the growth example)

**Before.** Promotions, when they happen, are based on instinct, not on where the business actually needs a lift.

**After.**
1. **Find the opportunity.** From the sales history the app finds:
   - the quietest stretch of the weekday (for example, a late-afternoon lull with about half the day's average orders);
   - the quietest day of the week;
   - menu items selling noticeably below their usual pace.
2. **Check the stock.** It never suggests promoting something the cafe is about to run out of. Items whose ingredients are low are listed as *held back*, with a note to restock first. This check only works because the inventory process is running, and it is the clearest link between the two lenses.
3. **Show the evidence.** Each idea shows the numbers behind it and a clearly labelled illustration of what a lift could be worth (an illustration, not a forecast).
4. **Draft the post.** The owner types the offer they want (for example "$1 off any latte") and AI writes a ready-to-post Instagram caption and an in-store sign. AI never invents a discount the owner didn't choose.
5. **Brainstorm freely.** Next to the data-driven ideas is a chat for anything the data can't see: events, seasonal specials, student promotions around exams, partnerships, social content. It knows the cafe's best sellers and what is low on stock, so it won't push something that's about to run out, and it won't invent figures.

---

## 6. The business case

### Where the value comes from

| Lever | Lens | How Luxor Ops moves it |
|---|---|---|
| Owner time | Processes | The week is built in one click and reviewed, instead of rebuilt by hand every week |
| Coverage | Processes | Gaps are found when the week is built, not on the day |
| Fairness and retention | Processes | Hours and unpopular shifts are spread and visible, which matters with a part-time team |
| Stock-outs | Processes | Low stock is flagged before it runs out |
| Waste and loss | Processes | Variance shows, in dollars, where stock goes missing |
| Over-ordering | Processes | Reorder quantities come from actual usage, not guesses |
| Sales in quiet periods | Growth | Promotions aimed at the hours, days and items that need them |

### How we would measure it

The prototype runs on sample data, so there are no real results yet, and none are claimed. A pilot sets the baseline in its first two weeks:

| Measure | Lens | Baseline | Target |
|---|---|---|---|
| Owner hours spent on the schedule each week | Processes | [__ h] | [__ h] |
| Uncovered hours per week | Processes | [__] | [__] |
| Stock-outs per week | Processes | [__] | [__] |
| Variance (loss) per week | Processes | [$__] | [$__] |
| Orders in the promoted window | Growth | [__ / week] | [__ / week] |

### What it costs to run

- Hosting on an always-on web server: [$__ / month].
- Database: currently on a free tier.
- AI: currently on Google Gemini's free tier; any provider can be used.
- Staff need no new hardware: everything works on their phones.

---

## 7. Design principles (where AI belongs, and where it doesn't)

1. **Rules and numbers decide.** The schedule, the reorder list and which promotions to suggest all come from rules and data, so they are repeatable and checkable.
2. **AI does language.** It explains a schedule, turns a free-text availability note into dates, writes a post, and helps brainstorm. It never makes the call.
3. **Show the evidence.** Every suggestion carries the figures behind it, so the owner can judge it.
4. **The owner approves.** Nothing publishes, posts or changes on its own.
5. **It works without AI.** If the AI service is down, scheduling, inventory and the promotion ideas all still work; only the written summaries and drafts wait.
6. **Privacy by default.** Only first names and aggregate figures go to the AI, never contact details.

Small businesses are wary of AI because they can't check it. Keeping AI to language, and decisions in rules the owner can see, is what makes adoption realistic.

---

## 8. What's real and what's illustrative

- **Real:** Luxor's staff roster and roles.
- **Sample:** sales (eight weeks in Clover's export format), the menu, recipes, stock levels, availability and hours targets. They exist to show the mechanism working, so any figure in the demo illustrates how the tool behaves, not Luxor's actual results.
- **Built to connect:** Clover sales and Sling timesheets can already be imported in their export formats.

---

## 9. Risks and how they're handled

| Risk | How it's handled |
|---|---|
| Staff don't keep availability up to date | Semester-long availability, a phone-first grid, and the owner sees who hasn't submitted |
| Recipes or stock counts are inaccurate | Counts regularly reset the estimate; the variance report makes errors visible |
| The owner doesn't trust an automated schedule | Every rule is visible, every gap is explained, and any shift can be edited and locked |
| AI says something wrong | AI never decides anything; its output is wording the owner reads and can ignore |
| The tool feels like too much | Scope cut to staffing, stock and promotions; sales reporting stays in Clover |

---

## 10. Next steps: a four-week pilot

| Week | Goal |
|---|---|
| 1 | Connect real data: a Clover export, the real menu and recipes, and a first full stock count |
| 2–3 | Run side by side: build the schedule both ways and compare the owner's time and the gaps |
| 4 | Test one suggested promotion and measure orders against the same hours in previous weeks |

After the pilot: a live Clover connection instead of exports, real sign-in for staff, and a decision on whether to extend to ordering directly from suppliers.

---

## 11. How to see it

1. Open https://luxor-ops-sopv.onrender.com and sign in as **Abdel Hassan — owner**.
2. **Home** shows the two halves: *Run the cafe* (schedule gaps, team, items to reorder, variance) and *Grow the cafe* (promotion ideas).
3. **Schedule → Generate / Regenerate** builds next week; read the AI summary, the coverage strip and the fairness table.
4. **Inventory → Reorder** and **Variance** show what to restock and where stock goes missing.
5. **Promotions** shows the data-driven ideas, the held-back items, the post drafting and the brainstorm chat.
6. Sign out and sign in as any staff member to see the phone view: shifts, availability and time off.
