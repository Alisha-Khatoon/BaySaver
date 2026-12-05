import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import Header from "./components/Header.jsx";
import Board from "./components/Board.jsx";
import StuckCars from "./components/StuckCars.jsx";
import Notebook from "./components/Notebook.jsx";
import Decisions from "./components/Decisions.jsx";
import Bookings from "./components/Bookings.jsx";
import Models from "./components/Models.jsx";

// The whole screen. Data flow:
//   /api/state   -> board, stuck cars, decisions, KPIs   (refreshed after every action)
//   /api/agent/run + polling -> the live notebook
export default function App() {
  const [state, setState] = useState(null);
  const [prevBoard, setPrevBoard] = useState(null);   // board before the run: highlights what the agent changed
  const [steps, setSteps] = useState([]);
  const [run, setRun] = useState(null);               // {id, mode, done, result, error}
  const [bookings, setBookings] = useState(null);
  const [models, setModels] = useState(null);
  const [error, setError] = useState("");
  const timer = useRef(null);

  const refresh = useCallback(async () => {
    try {
      setState(await api.state());
      api.bookings().then(setBookings).catch(() => {});
    } catch (e) {
      setError(`Can't reach the backend: ${e.message}. Is it running on port 8000?`);
    }
  }, []);

  useEffect(() => {
    refresh();
    api.models().then(setModels).catch(() => {});
    return () => clearInterval(timer.current);
  }, [refresh]);

  const guard = (fn) => async (...args) => {
    setError("");
    try {
      await fn(...args);
    } catch (e) {
      setError(e.message);
    }
  };

  const startRun = guard(async (mode) => {
    const { run_id } = await api.startRun(mode);
    setPrevBoard(state.board);
    setSteps([]);
    setRun({ id: run_id, mode, done: false });
    let since = 0;
    clearInterval(timer.current);
    timer.current = setInterval(async () => {
      try {
        const r = await api.runStatus(run_id, since);
        since = r.next;
        if (r.steps.length) {
          setSteps((old) => [...old, ...r.steps]);
          refresh();                                   // board changes as decisions land
        }
        if (r.done) {
          clearInterval(timer.current);
          setRun({ id: run_id, mode, done: true, result: r.result, error: r.error });
          refresh();
        }
      } catch (e) {
        clearInterval(timer.current);
        setError(e.message);
      }
    }, 800);
  });

  const reset = guard(async () => {
    clearInterval(timer.current);
    await api.reset();
    setSteps([]);
    setRun(null);
    setPrevBoard(null);
    await refresh();
  });

  const reply = guard(async (ro, choice) => {
    await api.reply(ro, choice);
    await refresh();
  });

  const decide = guard(async (ro, approve) => {
    await api.decide(ro, approve);
    await refresh();
  });

  if (!state) {
    return <div className="loading">{error || "Loading the service drive…"}</div>;
  }

  const running = run && !run.done;
  return (
    <div className="app">
      <Header state={state} running={running} onRun={startRun} onReset={reset} />
      {error && <div className="error-bar" onClick={() => setError("")}>{error} <span>✕</span></div>}
      <main className="grid">
        <section className="panel span-3">
          <StuckCars stuck={state.stuck} />
        </section>
        <section className="panel span-9">
          <Board state={state} prevBoard={prevBoard} />
        </section>
        <section className="panel span-5 tall">
          <Notebook steps={steps} run={run} />
        </section>
        <section className="panel span-7 tall">
          <Decisions decisions={state.decisions} onReply={reply} onDecide={decide} />
        </section>
        <section className="panel span-7">
          <Bookings data={bookings} />
        </section>
        <section className="panel span-5">
          <Models data={models} />
        </section>
      </main>
      <footer>BaySaver · Team Kaizen · Tek-Qubit 2026 · demo data is synthetic, built from real-world patterns</footer>
    </div>
  );
}
