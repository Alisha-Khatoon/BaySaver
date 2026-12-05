# BaySaver API: guide for the dashboard

Start the backend (from `backend/`):

```
uvicorn app.main:app --reload
```

- API base: `http://localhost:8000`
- Click-to-try docs: `http://localhost:8000/docs` (every endpoint, with a "Try it out" button)
- CORS is open, so the Vite dev server (`localhost:5173`) can call it directly.
- Times come two ways: `start`/`end` = minutes after 7:00 AM opening (use for drawing),
  `*_label` = ready-to-show text like `"9:45 AM"`.

## The demo story (what the screen should let a judge do)

1. Open the dashboard → it's **9:05 AM**, 4 cars are stuck (red).
2. Click **Run agent** → the notebook fills in **live**, step by step.
3. Board updates: Sarah's car moves, Kevin's is scheduled, Grace and Sam get SMS questions.
4. Click **"Customer replies 1"** on Grace or Sam → their plan is applied.
5. Side panels: upcoming risky bookings, the ML report card.
6. **Reset** to run it again.

## Endpoints

| Method | URL | What for |
|---|---|---|
| GET | `/api/state` | Everything on screen: board, stuck cars, decisions, KPIs |
| POST | `/api/reset` | Back to 9:05 AM, nothing decided |
| POST | `/api/agent/run` | Start the agent. Body `{"mode": "auto"}` (AI) or `{"mode": "fast"}` (playbook, ~2 s, demo backup). Returns `{"run_id"}` |
| GET | `/api/agent/run/{run_id}?since=N` | Poll ~every 1 s for new notebook steps (see below) |
| POST | `/api/customer/{ro}/reply` | Simulate the customer's SMS reply. Body `{"choice": 1}` or `{"choice": 2}` |
| POST | `/api/advisor/{ro}/decide` | Advisor approves/rejects an AI override. Body `{"approve": true}` |
| GET | `/api/options/{ro}` | What-if: all priced options for one stuck car |
| GET | `/api/bookings` | Upcoming appointments at risk + what was secured |
| GET | `/api/models` | ML report card (honest-ETA coverage, likely-parts accuracy) |

Errors: `404` = no such run/car, `409` = not allowed right now (e.g. agent already running,
customer already answered), `422` = bad input. Each has a `detail` message to show.

## Live notebook (polling)

```js
const { run_id } = await post("/api/agent/run", { mode: "auto" });
let since = 0;
const timer = setInterval(async () => {
  const r = await get(`/api/agent/run/${run_id}?since=${since}`);
  appendSteps(r.steps);      // only the NEW steps since last time
  since = r.next;
  if (r.done) { clearInterval(timer); showResult(r.result); refreshState(); }
}, 1000);
```

The AI mode can take 20–90 s on Groq's free tier (rate limits), so show each step as it
arrives. That's the impressive part. Keep a **Fast mode** toggle for bad Wi-Fi.

Step kinds to render:

| `kind` | Show as |
|---|---|
| `tool` | "🔧 find_options(RO-1043)" + short result (`result.status`, `result.engine_pick`, or `result.error` in red) |
| `thought` | the AI's own words (italic) |
| `check` | ⚠️ "code caught the AI finishing early" |
| `llm_failed` / `takeover` | ⚡ "AI unavailable, playbook took over" |
| `finish` | the AI's notes |

## Shapes (real examples)

`GET /api/state` → `board[]` item:
```json
{"ro": "RO-1031", "customer": "Daniel R.", "vehicle": "Ford F-150", "job": "Front pads + rotors",
 "bay": "B1", "tech": "Maria", "start": 0, "end": 165, "start_label": "7:00 AM",
 "end_label": "9:45 AM", "promised_label": "3:00 PM", "late": false,
 "status": "in_progress", "waiter": false, "lunch_pause": false}
```
`status` is `done` | `in_progress` | `upcoming`. Draw one row per bay (`bays[]`), x-axis 7 AM–6 PM.

`stuck[]` item:
```json
{"ro": "RO-1043", "customer": "Sarah K.", "vehicle": "Honda Civic", "part": "BP-220",
 "why": "part not free on our shelf", "on_lift": true, "safety": true, "promised": "5:00 PM"}
```

`decisions[]` item:
```json
{"ro": "RO-1043", "status": "applied", "consent": "auto",
 "reason": "engine pick: keeps promises at the lowest true cost",
 "option": {"title": "Borrow the BP-220 reserved for RO-1058; courier its replacement from Store B (Eastside)",
            "ready": "10:25 AM", "true_cost_usd": 39, "broken_promises": 0,
            "other_customers_made_late": [], "customer_consent": "auto"},
 "message": {"text": "Hi Sarah, good news: your Honda Civic will be ready by 10:25 AM, ...",
             "by": "template", "kind": "early"}}
```
`status`: `applied` | `awaiting_customer` (show the SMS + "Reply 1 / Reply 2" buttons) |
`awaiting_advisor` (show Approve / Reject) | `advisor_callback` | `rejected`.
`message.by` is `llm` or `template`: worth a small badge ("written by AI, fact-checked").

`kpis`:
```json
{"cars_on_board": 25, "late_pickups": 0, "cars_stuck": 4, "decisions_applied": 0,
 "awaiting_customer": 0, "awaiting_advisor": 0, "courier_runs": 0, "true_cost_usd": 0}
```
