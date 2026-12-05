# BaySaver dashboard (React + Vite)

The screen judges see: the bay board, stuck cars, the agent's live notebook,
decisions with customer SMS, risky bookings and the ML report card.

## Run it (needs the backend running)

Terminal 1, the backend (from `backend/`, see the main README):
```
uvicorn app.main:app --reload          # http://localhost:8000
```
Terminal 2, the dashboard (from `frontend/`):
```
npm install
npm run dev                            # http://localhost:5173
```
`vite.config.js` forwards `/api/...` calls to the backend on port 8000, so no URLs to set.

## Files

| File | What it shows |
|---|---|
| `src/App.jsx` | Layout + data flow: loads `/api/state`, starts runs, polls the notebook |
| `src/api.js` | Every backend call in one place (matches `docs/API.md`) |
| `components/Header.jsx` | Clock, KPI chips, **Run agent** / **Fast mode** / **Reset** |
| `components/Board.jsx` | Bay board: one row per bay, 7 AM–6 PM, cars coloured by status; outline = changed by the agent |
| `components/StuckCars.jsx` | Cars waiting for a part |
| `components/Notebook.jsx` | The agent's steps, streamed live (polled every 0.8 s) |
| `components/Decisions.jsx` | What was decided, the SMS sent, "Customer replies 1/2" and advisor buttons |
| `components/Bookings.jsx` | Upcoming appointments at risk (ML) |
| `components/Models.jsx` | Model report card (held-out accuracy) |
| `src/styles.css` | All styling (Tekion-like navy + teal) |

## Demo flow to test before every push
1. Reset → 4 stuck cars, clock 9:05 AM.
2. **Fast mode** → notebook fills, stuck cars → 0, Kevin's car appears on B8, outlines show what changed.
3. On Grace (RO-1038) click **Customer replies "1"** → status turns *Applied*.
4. Reset → **Run agent** (needs `GROQ_API_KEY` in `backend/.env`) → slower, but shows the AI's thoughts.

`npm run build` must pass with no errors (the CI on GitHub runs it on every push).
