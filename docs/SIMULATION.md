# Simulation: BaySaver vs. today's process

`python -m app.sim.simulator` (from `backend/`, about 20 min) → prints the table and saves `backend/sim_results.json`.

## Result: 40 simulated days, 133 parts disruptions

| Per parts disruption | Today (competent advisor) | BaySaver | BaySaver + 7 AM parts check |
|---|---|---|---|
| Bay idle time | 55 min | **9.6 min** (−83%) | **0 min** |
| Time to a decision | 45 min of calls | **~1 second** | ~1 second |
| ETA told to the customer came true | 84% | **99%** | **99%** |
| Original pickup promise kept | 19.5% | 19.5% | **30.1%** |
| Average delay past promise | 49 h | 45 h (−7%) | 44 h (−10%) |
| Dealer spend (courier, rush, loaners) | $128 | **$101** (−21%) | **$97** (−24%) |
| Other customers made late | 2 | 2 | **0** |

**How to say it:** *"Against a competent advisor, in 133 identical disruptions, BaySaver
frees the bay 83% faster, decides in a second instead of 45 minutes of phone calls, and
99% of the times it gives customers come true, at 21% lower cost. With the morning parts
check, it keeps 1.5× as many original promises and never makes another customer late."*

**What NOT to claim:** that BaySaver makes parts arrive faster. Most disruptions are
physically unavoidable (the part simply isn't nearby), so the original promise breaks
in both worlds. BaySaver's value is *what happens around* that: no idle bay, an instant
decision, and the truth told early.

## Why the test is fair (judges will ask)

1. **Same disruptions, same truth.** Each simulated day is generated once from a seed;
   both arms face identical problems and identical *real* supplier delivery times.
2. **Truth ≠ prediction.** Outcomes use delivery times drawn from the same rule the ML
   history came from, not the model's predictions. Trusting a quote is punished.
3. **Same solver for both.** The real CP-SAT scheduler re-plans the day in both arms, so
   neither side gets a magic always-free technician. Today's re-plan is *optimal*, which is
   kinder than a busy advisor with a whiteboard.
4. **A competent baseline.** Today's advisor checks the shelf for superseded part numbers,
   phones sister stores nearest-first, and rush-orders when nothing is nearby.
5. **Conservative headline.** The middle column gives BaySaver no credit for detecting
   problems early; that's shown separately.
6. **Rush can't beat a stock-out** in either arm.

## Assumptions (all in `app/sim/simulator.py`, easy to change and re-run)

| Assumption | Value | Why |
|---|---|---|
| Advisor time to phone stores and arrange a part | 45 min | Calls to 2 stores + supplier + updating the RO; deliberately modest |
| A sister store has the part | Store B 45%, Store C 35% | Mid-size dealer group, common parts |
| Disruption mix | 75% missing, 17% wrong part, 8% backorder | Backorder share ≈ the suppliers' backorder rates in our history |
| Disruptions per day | 2–6 | |
| Delay cost (shadow) | $10 per business hour late | Dealer-tunable, like the promise-break weight |

## Bugs this simulation caught in the product (and fixed)

- **Cost ignored how late.** A 2-hour delay and a 2-week delay cost the same, so a cheap
  order could beat a fast transfer. Now true cost includes `$10 × business hours late`.
- **An unfair first draft** (spare parts left on the shelf, and an always-free technician
  for the baseline) was found and removed before any number was reported.

## ⚠ Deck update needed

The ideation deck quoted the v0 prototype's numbers (−49% idle, 81% vs 63% on time,
18/59 prevented). Replace them with this table: v1's numbers are lower in places, but
every one of them survives a judge's "how did you get that?".
