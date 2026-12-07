import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { describe } from "./lib/story.js";
import Floor from "./components/Floor.jsx";
import AgentPanel from "./components/AgentPanel.jsx";
import { StockCard, OptionsCard, Phone } from "./components/Overlays.jsx";
import Board from "./components/Board.jsx";
import Decisions from "./components/Decisions.jsx";
import Bookings from "./components/Bookings.jsx";
import Results from "./components/Results.jsx";

const STEP_MS = 2600;   // how long each agent step stays in the spotlight
const TABS = ["Shop floor", "Schedule", "Bookings", "Results"];

// Data flow:
//   /api/state                  -> `live`: the real shop right now
//   /api/agent/run + polling    -> `steps`: everything the agent did, in order
// The steps arrive as fast as the agent works; we play them back one at a time (`cursor`)
// so people can follow. While playing, the floor shows the shop as it was when the run
// started (`base`) plus the decisions up to the current step. After the last step: `live`.
export default function App() {
  const [tab, setTab] = useState(TABS[0]);
  const [live, setLive] = useState(null);
  const [base, setBase] = useState(null);
  const [steps, setSteps] = useState([]);
  const [run, setRun] = useState(null);
  const [cursor, setCursor] = useState(-1);
  const [playing, setPlaying] = useState(true);
  const [phoneRo, setPhoneRo] = useState(null);
  const [bookings, setBookings] = useState(null);
  const [models, setModels] = useState(null);
  const [results, setResults] = useState(null);
  const [error, setError] = useState("");
  const timer = useRef(null);
  const names = useRef({});

  const refresh = useCallback(async () => {
    try {
      setLive(await api.state());
      api.bookings().then(setBookings).catch(() => {});
    } catch (e) {
      setError(`Can't reach the backend: ${e.message}. Is it running on port 8000?`);
    }
  }, []);

  useEffect(() => {
    refresh();
    api.models().then(setModels).catch(() => {});
    api.results().then(setResults).catch(() => {});
    return () => clearTimeout(timer.current);
  }, [refresh]);

  // Playback: move the spotlight one step forward every STEP_MS while playing.
  useEffect(() => {
    if (!playing || cursor >= steps.length - 1) return;
    const t = setTimeout(() => setCursor((c) => c + 1), cursor < 0 ? 300 : STEP_MS);
    return () => clearTimeout(t);
  }, [playing, cursor, steps.length]);

  const guard = (fn) => async (...args) => {
    setError("");
    try { await fn(...args); } catch (e) { setError(e.message); }
  };

  const startRun = guard(async (mode) => {
    const { run_id } = await api.startRun(mode);
    setBase(live);
    setSteps([]);
    setCursor(-1);
    setPlaying(true);
    setPhoneRo(null);
    setRun({ id: run_id, mode, done: false });
    let since = 0;
    clearTimeout(timer.current);
    const poll = async () => {
      try {
        const r = await api.runStatus(run_id, since);
        const from = r.next - r.steps.length;          // place steps by position: no duplicates
        if (r.steps.length) setSteps((old) => [...old.slice(0, from), ...r.steps]);
        since = r.next;
        if (r.done) {
          setRun({ id: run_id, mode, done: true, result: r.result, error: r.error });
          refresh();
          return;
        }
        timer.current = setTimeout(poll, 800);          // one request at a time
      } catch (e) { setError(e.message); }
    };
    poll();
  });

  const reset = guard(async () => {
    clearTimeout(timer.current);
    await api.reset();
    setSteps([]); setRun(null); setCursor(-1); setBase(null); setPhoneRo(null);
    await refresh();
  });

  // After an approval, open the phone on the first customer who now has to answer.
  const openFirstAsk = (s, skip) => {
    const ask = s.decisions.find((d) => d.status === "awaiting_customer" && d.message && d.ro !== skip);
    setPhoneRo(ask ? ask.ro : null);
  };
  const approve = guard(async (ro) => { await api.decide(ro, true); const s = await api.state(); setLive(s); openFirstAsk(s); });
  const approveAll = guard(async () => { await api.approveAll(); const s = await api.state(); setLive(s); openFirstAsk(s); });
  const reply = guard(async (ro, choice) => { await api.reply(ro, choice); const s = await api.state(); setLive(s); openFirstAsk(s, ro); });
  const decide = guard(async (ro, ok) => { await api.decide(ro, ok); await refresh(); });

  // ---- what the screen shows -----------------------------------------------------------
  const watching = !!run && (!run.done || cursor < steps.length - 1);
  for (const s of [base, live]) for (const c of [...(s?.board || []), ...(s?.stuck || [])]) names.current[c.ro] = c.customer;
  const name = (ro) => names.current[ro] || ro;
  const optionsByRo = useMemo(() => {
    const m = {};
    for (const s of steps) if (s.tool === "find_options" && s.result?.options) m[s.args.ro] = s.result.options;
    return m;
  }, [steps]);
  const ctx = { name, optionTitle: (ro, id) => optionsByRo[ro]?.find((o) => o.id === id)?.title || id };
  const log = useMemo(() => steps.map((s) => describe(s, ctx)), [steps, optionsByRo]); // eslint-disable-line

  const decisionsByRo = useMemo(() => {
    const m = {};
    if (watching) {
      steps.slice(0, cursor + 1).forEach((s) => {
        if (s.tool === "commit_option" && s.result?.status) {
          const option = optionsByRo[s.args.ro]?.find((o) => o.id === s.args.option_id) || {};
          m[s.args.ro] = { ro: s.args.ro, status: s.result.status, option };
        }
      });
    } else if (live) {
      for (const d of live.decisions) m[d.ro] = d;
    }
    return m;
  }, [watching, steps, cursor, live, optionsByRo]);

  if (!live) return <div className="loading">{error || "Opening the service drive…"}</div>;

  const shown = watching && base ? base : live;
  const cur = watching ? log[cursor] : null;
  const focus = { any: false, set: new Set() };
  if (cur?.focus) { focus.any = true; focus.set.add(cur.focus); }
  if (cur?.focusMany) { focus.any = true; cur.focusMany.forEach((r) => focus.set.add(r)); }
  if (cur?.card) focus.any = true;
  const phoneItem = phoneRo && live.decisions.find((d) => d.ro === phoneRo && d.message);
  const phoneCustomer = phoneItem && name(phoneItem.ro);

  return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="logo">B</span><div><b>BaySaver</b><small>{live.dealer} · service drive</small></div></div>
        <nav>{TABS.map((t) => <button key={t} className={t === tab ? "on" : ""} onClick={() => setTab(t)}>{t}</button>)}</nav>
        <div className="top-right">
          <span className={`pill ${live.sms_live ? "good" : ""}`}>{live.sms_live ? "Live SMS" : "SMS on screen"}</span>
          <span className="pill">{live.approval === "every_change" ? "You approve every change" : "Auto for small changes"}</span>
          <span className="clock">{live.now_label}</span>
        </div>
      </header>
      {error && <div className="error-bar" onClick={() => setError("")}>{error} <span>✕</span></div>}

      {tab === "Shop floor" && (
        <main className="stage">
          <div className="stage-left">
            <div className="floor-wrap">
              <Floor state={shown} decisionsByRo={decisionsByRo} focus={focus} name={name}
                     onApprove={approve} onOpenPhone={setPhoneRo} />
              {cur?.card?.type === "stock" && <StockCard card={cur.card} name={name} />}
              {cur?.card?.type === "options" && <OptionsCard card={cur.card} />}
              {phoneItem && !watching && (
                <Phone item={{ ...phoneItem, customer: phoneCustomer }} onReply={reply} onClose={() => setPhoneRo(null)} />
              )}
            </div>
            {log.length > 0 && (
              <div className="caption">
                <span className="step-no">{watching ? `STEP ${cursor + 1} OF ${steps.length}${run.done ? "" : "+"}` : "DONE"}</span>
                <span className="cap-text">{watching ? cur?.caption || "Starting…" : finalCaption(live)}</span>
                <span className="cap-btns">
                  <button onClick={() => { setPlaying(false); setCursor((c) => Math.max(0, c - 1)); }} title="Back">‹</button>
                  <button onClick={() => setPlaying((p) => !p)} title={playing ? "Pause" : "Play"}>{playing ? "❚❚" : "▶"}</button>
                  <button onClick={() => { setPlaying(false); setCursor((c) => Math.min(steps.length - 1, c + 1)); }} title="Next">›</button>
                  <button onClick={() => setCursor(steps.length - 1)} title="Jump to the latest step">⏭</button>
                </span>
              </div>
            )}
          </div>
          <AgentPanel state={watching && base ? { ...base, decisions: Object.values(decisionsByRo) } : live}
                      log={log} cursor={watching ? cursor : log.length} run={run} busy={watching}
                      onRun={startRun} onReset={reset} onApproveAll={approveAll}
                      onJump={(i) => { setPlaying(false); setCursor(i); }} />
        </main>
      )}
      {tab === "Schedule" && (
        <main className="grid">
          <section className="panel span-12"><Board state={live} prevBoard={base?.board} /></section>
          <section className="panel span-12"><Decisions decisions={live.decisions} onReply={reply} onDecide={decide} /></section>
        </main>
      )}
      {tab === "Bookings" && <main className="grid"><section className="panel span-12"><Bookings data={bookings} /></section></main>}
      {tab === "Results" && <Results data={results} models={models} />}
      <footer>BaySaver · Team Kaizen · Tek-Qubit 2026 · demo data is synthetic, built from real-world patterns</footer>
    </div>
  );
}

function finalCaption(s) {
  const k = s.kpis;
  const ask = s.decisions.filter((d) => d.status === "proposed" || d.status === "awaiting_advisor").length;
  if (ask) return `${ask} fix${ask > 1 ? "es" : ""} ready. Tap Approve on a car, or Approve all.`;
  if (k.awaiting_customer) return `Fixes applied. ${k.awaiting_customer} customer(s) asked by text; walk-ins fill the freed gaps.`;
  return `All cars moving. ${k.walk_ins_fitted} walk-ins fitted (+$${k.walk_in_revenue}). Nobody else made late.`;
}
