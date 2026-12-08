import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { describe, STAGES, stageOf, plainFix } from "./lib/story.js";
import Home from "./components/Home.jsx";
import Floor from "./components/Floor.jsx";
import AgentPanel from "./components/AgentPanel.jsx";
import { StockCard, OptionsCard, Phone, BadMessageCard } from "./components/Overlays.jsx";
import Board from "./components/Board.jsx";
import Decisions from "./components/Decisions.jsx";
import Bookings from "./components/Bookings.jsx";
import Results from "./components/Results.jsx";

// How long each agent step stays in the spotlight: cards need time to read.
const dwell = (step) => (step?.tool === "find_options" ? 4600 : step?.tool === "check_part" ? 3400
  : step?.tool === "commit_option" ? 3200 : 2400);
const TABS = ["Shop floor", "Schedule", "Bookings", "Results"];
const TAB_LABEL = { "Shop floor": "Shop floor", Schedule: "Bay schedule", Bookings: "Upcoming bookings", Results: "Results" };

// Data flow:
//   /api/state                  -> `live`: the real shop right now
//   /api/agent/run + polling    -> `steps`: everything the agent did, in order
// The steps arrive as fast as the agent works; we play them back one at a time (`cursor`)
// so people can follow. While playing, the floor shows the shop as it was when the run
// started (`base`) plus the decisions up to the current step. After the last step: `live`.
export default function App() {
  const [tab, setTab] = useState(TABS[0]);
  // "home" = the explainer page; "#demo" in the address = the live demo (so reload keeps you there)
  const [page, setPage] = useState(() => (window.location.hash === "#demo" ? "demo" : "home"));
  useEffect(() => {
    const onHash = () => setPage(window.location.hash === "#demo" ? "demo" : "home");
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const go = (p) => { window.location.hash = p === "demo" ? "demo" : ""; setPage(p); window.scrollTo(0, 0); };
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
  const [pending, setPending] = useState(null);
  const [intro, setIntro] = useState(true);       // the "what is this" banner, until the first run   // {ro?, label} while a click is being processed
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
    const t = setTimeout(() => setCursor((c) => c + 1), cursor < 0 ? 300 : dwell(steps[cursor]));
    return () => clearTimeout(t);
  }, [playing, cursor, steps.length]); // eslint-disable-line

  const guard = (fn) => async (...args) => {
    setError("");
    try { await fn(...args); } catch (e) { setError(e.message); }
  };

  // Follow a run: poll its steps one request at a time and play them back.
  const watchRun = (run_id, mode, from) => {
    setBase(from);
    setIntro(false);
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
        const at = r.next - r.steps.length;            // place steps by position: no duplicates
        if (r.steps.length) setSteps((old) => [...old.slice(0, at), ...r.steps]);
        since = r.next;
        if (r.done) {
          setRun({ id: run_id, mode, done: true, result: r.result, error: r.error });
          refresh();
          return;
        }
        timer.current = setTimeout(poll, 800);
      } catch (e) { setError(e.message); }
    };
    poll();
  };

  // Start the agent. The button reacts at once ("Starting…"), extra clicks are ignored,
  // and if a run is already going (another click, a reload) we simply follow that run.
  const starting = useRef(false);
  const startRun = async (mode) => {
    if (starting.current || pending) return;
    starting.current = true;
    setPending({ label: "Starting the agent…" });
    setIntro(false);
    setError("");
    try {
      const { run_id } = await api.startRun(mode);
      watchRun(run_id, mode, live);
    } catch (e) {
      const s = await api.state().catch(() => null);
      if (s?.active_run) watchRun(s.active_run, mode, s);
      else setError(e.message);
    } finally {
      starting.current = false;
      setPending(null);
    }
  };

  // Page reloaded (or opened) while this visitor's agent is still running: pick it up.
  useEffect(() => {
    if (live?.active_run && !run) watchRun(live.active_run, "auto", live);
  }, [live?.active_run]); // eslint-disable-line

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
  // Every button that changes the shop goes through `act`: one request at a time, a visible
  // "working" state, and clicks during it are ignored (a second click used to fail with 409).
  const act = (label, fn) => async (...args) => {
    if (pending) return;
    setPending({ ro: typeof args[0] === "string" ? args[0] : null, label });
    setError("");
    try { await fn(...args); } catch (e) { setError(e.message === "Failed to fetch" ? "The server didn't answer in time. Wait a few seconds; the page refreshes itself." : e.message); await refresh(); }
    finally { setPending(null); }
  };
  const approve = act("Approving…", async (ro) => { await api.decide(ro, true); const s = await api.state(); setLive(s); openFirstAsk(s); });
  const approveAll = act("Approving all…", async () => { await api.approveAll(); const s = await api.state(); setLive(s); openFirstAsk(s); });
  const reply = act("Updating the plan…", async (ro, choice) => { await api.reply(ro, choice); const s = await api.state(); setLive(s); openFirstAsk(s, ro); });
  const decide = act("Saving…", async (ro, ok) => { await api.decide(ro, ok); await refresh(); });

  // ---- what the screen shows -----------------------------------------------------------
  const watching = !!run && (!run.done || cursor < steps.length - 1);
  for (const s of [base, live]) for (const c of [...(s?.board || []), ...(s?.stuck || []), ...(s?.decisions || [])]) if (c.customer) names.current[c.ro] = c.customer;
  const name = (ro) => names.current[ro] || ro;
  const optionsByRo = useMemo(() => {
    const m = {};
    for (const s of steps) if (s.tool === "find_options" && s.result?.options) m[s.args.ro] = s.result.options;
    return m;
  }, [steps]);
  const ctx = { name, optionTitle: (ro, id) => optionsByRo[ro]?.find((o) => o.id === id)?.title || id,
                optionPlain: (ro, id) => { const o = optionsByRo[ro]?.find((x) => x.id === id); const t = o ? plainFix(o) : id; return t.charAt(0).toLowerCase() + t.slice(1); } };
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
      // If a car was already approved during playback, show what really happened to it.
      for (const d of live?.decisions || []) {
        if (m[d.ro] && d.status !== "proposed" && d.status !== "awaiting_advisor") m[d.ro] = d;
      }
    } else if (live) {
      for (const d of live.decisions) m[d.ro] = d;
    }
    return m;
  }, [watching, steps, cursor, live, optionsByRo]);

  if (page === "home") return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="logo">B</span><div><b>BaySaver</b><small>Service Drive AI</small></div></div>
        <nav>
          <button className="on">Overview</button>
          {TABS.map((t) => <button key={t} onClick={() => { setTab(t); go("demo"); }}>{TAB_LABEL[t]}</button>)}
        </nav>
        <div className="top-right">
          <span className="event">Built for Tekion Tek-Qubit 2026</span>
          <button className="btn-mint" onClick={() => go("demo")}>Launch demo →</button>
        </div>
      </header>
      <Home results={results} onEnter={() => go("demo")} onResults={() => { setTab("Results"); go("demo"); }} />
    </div>
  );
  if (!live) return <div className="loading">{error || "Setting up your own demo day (10–30 seconds the first time)…"}</div>;

  const shown = watching && base ? base : live;
  const cur = watching ? log[cursor] : null;
  const focus = { any: false, set: new Set() };
  if (cur?.focus) { focus.any = true; focus.set.add(cur.focus); }
  if (cur?.focusMany) { focus.any = true; cur.focusMany.forEach((r) => focus.set.add(r)); }
  if (cur?.card) focus.any = true;
  const waitingForAgent = watching && !run.done && cursor >= steps.length - 1;
  // "Working on Sarah · Find › Check stock › Compare › Propose": the car is the one the
  // current (or next) investigation is about; the stage comes from the latest tool step.
  let tracker = null;
  if (watching && cursor >= 0) {
    let stage = null;
    for (let i = cursor; i >= 0 && stage === null; i--) stage = stageOf(steps[i]);
    const roAt = (i) => steps[i]?.args?.ro;
    let ro = roAt(cursor);
    if (!ro && steps[cursor]?.tool === "check_part") ro = steps.slice(cursor).find((x) => x.args?.ro)?.args.ro;
    if (!ro && stage !== 0) for (let i = cursor; i >= 0 && !ro; i--) ro = roAt(i);
    tracker = stage === null ? null : { stage, car: ro ? name(ro) : null };
  }
  const phoneItem = phoneRo && live.decisions.find((d) => d.ro === phoneRo && d.message);
  const phoneCustomer = phoneItem && name(phoneItem.ro);

  return (
    <div className="app">
      <header className="top">
        <div className="brand" onClick={() => go("home")} title="Back to the overview"><span className="logo">B</span><div><b>BaySaver</b><small>{live.dealer}</small></div></div>
        <nav>
          <button onClick={() => go("home")}>Overview</button>
          {TABS.map((t) => <button key={t} className={t === tab ? "on" : ""} onClick={() => setTab(t)}>{TAB_LABEL[t]}</button>)}
        </nav>
        <div className="top-right">
          <span className="pill good" title="Where customer messages go"><i className="dot" />{live.sms_live ? "Texts: live to phone" : "Texts: demo screen"}</span>
          <span className="pill good" title="Who has the last word on a fix"><i className="dot" />{live.approval === "every_change" ? "Advisor approval: on" : "Small fixes automatic"}</span>
          <span className="clock" title="A simulated demo day, not your clock"><small>Demo day</small>{live.now_label}</span>
        </div>
      </header>
      {error && <div className="error-bar" onClick={() => setError("")}>{error} <span>✕</span></div>}

      {tab === "Shop floor" && (
        <main className="stage">
          <div className="stage-left">
            {intro && !run && !live.decisions.length && (
              <div className="intro">
                <div className="intro-text">
                  <b>9:05 AM at a car service centre.</b> 4 cars can't be repaired because their parts are missing,
                  wrong or late. Press Run agent and watch BaySaver sort it out.
                </div>
                <ol className="intro-steps">
                  <li><b>Run agent</b></li>
                  <li><b>Approve</b></li>
                  <li><b>Reply as the customer</b></li>
                </ol>
                <button className="intro-run" disabled={!!pending} onClick={() => startRun("auto")}>Run agent</button>
                <button className="intro-x" onClick={() => setIntro(false)} title="Hide">✕</button>
              </div>
            )}
            <div className="floor-wrap">
              <Floor state={shown} decisionsByRo={decisionsByRo} focus={focus} name={name}
                     pending={pending} onApprove={approve} onOpenPhone={setPhoneRo} />
              {cur?.card?.type === "stock" && <StockCard card={cur.card} name={name} />}
              {cur?.card?.type === "options" && <OptionsCard card={cur.card} />}
              {cur?.card?.type === "badmsg" && <BadMessageCard card={cur.card} />}
              <Legend />
              {phoneItem && !watching && (
                <div className="modal-back" onClick={(e) => e.target === e.currentTarget && setPhoneRo(null)}>
                  <Phone item={{ ...phoneItem, customer: phoneCustomer }} busy={!!pending} onReply={reply} onClose={() => setPhoneRo(null)} />
                </div>
              )}
            </div>
            {(log.length > 0 || pending) && (
              <div className="caption">
                {watching && tracker && (
                  <div className="tracker">
                    <span className="who"><span>{run.mode === "test" ? "Staged test ·" : "Working on"}</span>{tracker.car ? tracker.car : "all cars"}</span>
                    <span className="stages">
                      {STAGES.map((st, i) => (
                        <span key={st} style={{ display: "contents" }}>
                          {i > 0 && <span className="stage-arrow">›</span>}
                          <span className={`stage-chip ${i < tracker.stage ? "done" : i === tracker.stage ? "cur" : ""}`}>{st}</span>
                        </span>
                      ))}
                    </span>
                  </div>
                )}
                <div className="cap-row">
                  <span className="step-no">{watching ? `STEP ${cursor + 1} OF ${steps.length}${run.done ? "" : "+"}` : pending ? "WORKING" : "DONE"}</span>
                  <span className="cap-text">
                    {pending ? <><i className="spin" /> {pending.label}</>
                      : watching ? <>{cur?.tag && <span className={`tag ${cur.tag.toLowerCase()}`}>{cur.tag}</span>}{cur?.caption || "Starting…"}</> : finalCaption(live)}
                    {waitingForAgent && <span className="thinking"> · working<b>.</b><b>.</b><b>.</b></span>}
                  </span>
                  <span className="cap-btns">
                    {watching && <span className={`autoplay ${playing ? "on" : ""}`}>{playing ? "Auto-playing" : "Paused"}</span>}
                    <button onClick={() => { setPlaying(false); setCursor((c) => Math.max(0, c - 1)); }} title="Back">‹</button>
                    <button onClick={() => setPlaying((p) => !p)} title={playing ? "Pause" : "Play"}>{playing ? "❚❚" : "▶"}</button>
                    <button onClick={() => { setPlaying(false); setCursor((c) => Math.min(steps.length - 1, c + 1)); }} title="Next">›</button>
                    <button onClick={() => setCursor(steps.length - 1)} title="Jump to the latest step">⏭</button>
                  </span>
                </div>
                <div className={`progress ${waitingForAgent || pending ? "wait" : ""}`}>
                  {(waitingForAgent || pending) ? <i /> : watching && playing && cursor < steps.length - 1
                    ? <i key={cursor} style={{ animationDuration: `${dwell(steps[cursor])}ms` }} /> : null}
                </div>
              </div>
            )}
          </div>
          <AgentPanel state={watching && base ? { ...base, decisions: Object.values(decisionsByRo) } : live}
                      log={log} cursor={watching ? cursor : log.length} run={run} busy={watching} pending={pending}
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
  const latest = Object.values(Object.fromEntries(s.decisions.map((d) => [d.ro, d])));
  const ask = latest.filter((d) => d.status === "proposed" || d.status === "awaiting_advisor").length;
  if (ask) return `${ask} fix${ask > 1 ? "es" : ""} ready. Approve them one by one, or all at once.`;
  if (k.awaiting_customer) return `Done. ${k.awaiting_customer} customer${k.awaiting_customer > 1 ? "s" : ""} still to reply.`;
  return `All cars moving. ${k.walk_ins_fitted} walk-ins fitted in (+$${k.walk_in_revenue}). Nobody else delayed.`;
}

// Colour key for the floor, so nobody has to guess.
function Legend() {
  const items = [["stuck", "Stuck"], ["proposed", "Needs your OK"], ["fixed", "Fixed"],
    ["ask", "Waiting on customer"], ["walk", "Walk-in"], ["work", "Normal job"]];
  return (
    <div className="legend">{items.map(([k, l]) => <span key={k}><i className={`sw ${k}`} />{l}</span>)}</div>
  );
}
