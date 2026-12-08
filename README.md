# BaySaver

**An AI agent that rescues a dealership service day when a part doesn't show up.**
Team Kaizen · Tekion Tek-Qubit 2026 · Theme 1

![BaySaver shop floor](docs/shopfloor.png)

Live demo: https://baysaver.onrender.com (free plan: the first visit can take ~50 s to wake up)



https://github.com/user-attachments/assets/67ddcc0a-0c80-45e3-b585-2bc1ea8d80bc





---

## The problem

A car is on the lift, the technician opens the box, and the part is wrong, missing or
backordered. Today an advisor spends about 45 minutes on the phone (other stores, suppliers,
the customer) while the bay sits idle, then guesses a new ready time that often turns out wrong.
One stuck car quietly delays everyone booked after it.

## What BaySaver does

1. **Stall Radar** finds every car blocked by a part, before or after it reaches the lift.
2. **Finds every real fix**: take a part off our own shelf, borrow one promised to a later
   customer, transfer from another store by courier, order, rush, or wait for a backorder.
3. **Re-plans the whole day for each option** (OR-Tools CP-SAT) and prices it honestly:
   *true cost = parts + courier + loaner + idle bay + broken promises + hours late.*
4. **Lets the advisor approve in one tap.** Small changes can go through automatically
   (configurable); anything that changes a customer's promise is asked of the customer.
5. **Writes the customer message**, checked so every time and price in it matches the plan,
   and sends it (Twilio WhatsApp/SMS in production; Telegram to the team phone for the demo).
6. **Backfills freed bays with walk-ins**, so a lost slot becomes revenue.
7. **Morning parts check (7 AM)** catches tomorrow's problems before the car arrives.

## Results: 40 simulated days, 133 parts disruptions

Same days, same disruptions and same real supplier delivery times for both sides; only the
way decisions are made changes. Details and fairness rules: [docs/SIMULATION.md](docs/SIMULATION.md).

| Per parts disruption | Today (competent advisor) | BaySaver | BaySaver + 7 AM check |
|---|---|---|---|
| Bay idle time | 55 min | **9.6 min** (−83%) | **0 min** |
| Time to a decision | 45 min of calls | **~1 second** | ~1 second |
| Ready time told to customer came true | 84% | **99%** | **99%** |
| Dealer spend (courier, rush, loaners) | $128 | **$101** (−21%) | **$97** (−24%) |
| Original promise kept | 19.5% | 19.5% | **30.1%** |
| Other customers made late | 2 | 2 | **0** |

BaySaver does not make parts arrive faster. Its value is what happens around the delay:
no idle bay, an instant decision, and an honest time told early.

## The ML inside

| Model | What it does | Result on held-out data |
|---|---|---|
| Honest ETA (XGBoost quantile regression) | Predicts the P80 arrival time instead of trusting the supplier's quote | 81% of ETAs held (target 80%); supplier quotes were kept only **13%** of the time |
| Likely parts | Predicts which parts a booking will need from its symptoms | 52% top-1 accuracy |
| Booking readiness | Scores tomorrow's bookings for parts risk (feeds the 7 AM check) | - |

## How the agent works

```
Stuck car ──► Agent (LLM tool-calling loop, Groq gpt-oss-120b)
                 │  list_stuck_cars → check_part → find_options → commit_option
                 ▼
         Scheduler (OR-Tools CP-SAT): re-plans the whole day for every option
                 ▼
         Validator: independent check of every plan (bays, techs, lunch, promises)
                 ▼
         Consent policy: auto / auto + notify / ask the customer
                 ▼
         Advisor one-tap approval ──► customer message (fact-checked) ──► re-plan + walk-in backfill
```

Guard rails, so the AI can't make the shop worse:
- The AI only **chooses**; code computes every time and price, and the validator rejects any bad plan.
- If the AI picks something other than the engine's best option, an advisor must decide.
- If the AI stops early, skips a car or the AI service is down, a rule-based playbook finishes the job.
- If the AI decides the same car twice, picks an option that was never checked, or writes a message whose
  times or prices aren't in the plan, the code blocks it.
- Messages go only to the team's demo phone, never to customer numbers; phone numbers are masked in the audit log.

## Tech stack

| Layer | Built with |
|---|---|
| Agent | Python, Groq API (`openai/gpt-oss-120b`), custom bounded tool-calling loop |
| Optimisation | Google OR-Tools CP-SAT (two-stage: promises first, then cost), greedy warm start |
| ML | XGBoost (quantile regression), scikit-learn, pandas, NumPy |
| Backend | FastAPI, Uvicorn |
| Frontend | React 19, Vite |
| Messaging | Twilio WhatsApp/SMS (production), Telegram Bot API (demo) |
| Quality | pytest (79 tests, run offline), GitHub Actions CI |
| Deployment | Docker, Render |

## Run it locally

```bash
# backend (Python 3.11+)
cd backend
python -m venv .venv && .venv\Scripts\activate        # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env                                  # then add your GROQ_API_KEY (optional)
uvicorn app.main:app --port 8000

# frontend (new terminal)
cd frontend
npm install
npm run dev                                             # open http://localhost:5173
```

Without a `GROQ_API_KEY`, use **Fast mode**: the same tools driven by the rule-based playbook.
Tests: `cd backend && python -m pytest -q`.

## Try the demo

1. **Shop floor** tab: four cars are stuck (red).
2. Press **Run agent**: watch each step: stock check, A/B/C options, proposal.
3. Press **Approve all**: fixes are applied, customers who must agree get a message, walk-ins fill the gaps.
4. Act as the customer with **Reply 1 / Reply 2**.
5. **Results** tab: the 40-day simulation and model report card.
6. **🛡 Test the guard rails**: a staged AI makes 6 typical mistakes on purpose (deciding without looking,
   overriding without a reason, inventing an option, deciding twice, a message with made-up facts, quitting
   early). Each one is stopped live by the same safety code the real agent runs through.

## Repository map

```
backend/app/
  agent/    agent loop, tools, LLM client, message writer + fact check, delivery (Twilio/Telegram)
  engine/   scheduler (CP-SAT), greedy planner, validator, consent policy, recovery options
  ml/       ETA model, likely-parts model, readiness score
  data/     synthetic dealership data generator and parts catalog
  sim/      40-day A/B simulation
  service.py, main.py   shop state and REST API
frontend/src/   React shop-floor dashboard
docs/           API.md, SIMULATION.md, DEPLOY.md
```

## Honest limits

- Demo data is synthetic, generated from real-world patterns; no real dealership data was used.
- State lives in memory (one demo shop). Production path: PostgreSQL for state, Redis for the
  live queue, LangSmith for agent tracing, and Tekion's DMS APIs in place of the generator.
- Twilio trial accounts cannot send custom text, so the live demo delivers through Telegram.

## Team Kaizen

- **Alisha Khatoon**: backend, agent, ML
- **Pallavi Kumari**: dashboard
- **Asmi Srivastava**: deployment
