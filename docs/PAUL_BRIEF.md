# Luxor Cafe: two ways AI changes a small business

*A working prototype, built on Luxor Cafe. Draft to send to Paul; edit the voice to your own.*

## Email draft

Subject: Luxor Cafe prototype: AI for processes and AI for growth

Hi Paul,

Thank you again for the conversation last week. I kept working on the Luxor Cafe idea and wanted to show you where it landed.

Talking it through with a few people in consulting, I came to see that "AI transformation" at a business like this splits into two different jobs. One is fixing how the business runs. The other is helping it grow. So I built one working example of each, on the same data, and put them in one app.

- Link: https://luxor-ops.onrender.com
- Access code: [paste the code from Render]
- Sign in as "Abdel Hassan — owner". The first load can take up to a minute while the server wakes.

A one-page summary is below. I would value your view on whether this is the right way to break the problem down.

Best,
Adam

## The one-page summary

**The business.** Luxor Cafe takes payments on Clover, schedules about 22 part-time staff by hand in Sling, and has no inventory tracking. The owner's week goes on building the schedule and guessing what to reorder.

**How I broke the problem down.**

| | AI for processes | AI for growth |
|---|---|---|
| Question | How do we run the cafe with less effort and less waste? | How do we bring in more sales? |
| What I built | Staff scheduling and ingredient inventory | Promotion suggester |
| What it replaces | A hand-built weekly schedule; reordering by guesswork | Promotions chosen by instinct |

**Example 1, processes: scheduling and inventory.**
- Staff enter availability on their phones. A constraint solver builds the week: every hard rule holds (availability, maximum hours, rest between shifts, who can open and close), and hours are spread fairly. In the demo it fills next week for 22 staff with no coverage gaps in under 30 seconds.
- Each Clover sale draws down ingredients through the recipes, so the app knows what is running low. The demo shows six ingredients to reorder, with quantities, and a variance report of where stock is going missing.

**Example 2, growth: promotion suggester.**
- From the same sales and stock data it finds where a promotion would help: weekday 4–7pm runs at about half the day's average orders, Sunday is the quietest day, and one menu item is selling about a quarter below its usual pace.
- It will not suggest promoting something the cafe is about to run out of. In the demo it holds back Hazelnut Latte because the syrup is at its reorder point. That check only exists because the process side is already running.
- The owner types the offer and gets a ready-to-post caption and an in-store sign.

**The design rule in both.** Numbers and rules make the decisions; AI only does the language (explaining a schedule, wording a post). Every suggestion shows the figures behind it, and the app still works if the AI is unavailable.

**What is real and what is not.** The staff roster is Luxor's. Sales, recipes and stock levels are eight weeks of sample data in Clover's export format, so the figures above illustrate the mechanism and are not Luxor's results. The next step is a real Clover export and a first real stock count.

**What I would do next.** Run one real week of scheduling beside the manual one and compare the owner's time; load real sales; then test one suggested promotion and measure the lift against the same hours the week before.
