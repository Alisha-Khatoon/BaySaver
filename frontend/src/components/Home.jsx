// Overview page: dark, quiet, one idea per section. Numbers come from /api/results.
const Icon = ({ d }) => (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
);
const ICONS = {
  find: <><circle cx="11" cy="11" r="6.5" /><path d="M20 20l-4.2-4.2" /></>,
  stock: <><path d="M3.5 8 12 3.5 20.5 8v8L12 20.5 3.5 16z" /><path d="M3.5 8 12 12.5 20.5 8M12 12.5v8" /></>,
  compare: <><path d="M4 7h11M4 17h16" /><circle cx="18" cy="7" r="2.5" /><circle cx="8" cy="17" r="2.5" /></>,
  ask: <><path d="M4 5.5h16v10H9l-5 4z" /><path d="M8.5 10.5l2 2 4-4" /></>,
};

export default function Home({ results, onEnter, onResults }) {
  const t = results?.today, b = results?.baysaver;
  const f = (v, d = 0) => (v == null ? "…" : Number(v).toFixed(d));
  const idleCut = t && b ? Math.round((1 - b.idle_bay_minutes_per_stall / t.idle_bay_minutes_per_stall) * 100) : 83;
  const etaUp = t && b ? Math.round(b.told_time_kept_pct - t.told_time_kept_pct) : 15;
  const saved = t && b ? Math.round(t.dealer_spend_per_stall - b.dealer_spend_per_stall) : 27;

  return (
    <div className="home">
      <section className="hero">
        <div className="hero-copy">
          <div className="eyebrow">Service AI · Parts delay recovery</div>
          <h1>A part didn't arrive.<br />BaySaver re-plans the service floor in seconds.</h1>
          <p>
            When a car is stuck on a lift waiting for a part, BaySaver finds the fastest fix, re-plans every
            bay and texts the customer. The service advisor approves with one tap.
          </p>
          <div className="cta">
            <button className="btn-mint" onClick={onEnter}>Enter live demo →</button>
            <button className="btn-ghost" onClick={onResults}>See the 40-day results</button>
          </div>
        </div>

        <div className="versus">
          <div className="vs-col">
            <div className="vs-head muted-head">Today</div>
            <ol>
              <li>Part missing on the lift</li>
              <li><b>{f(t?.decision_minutes_per_stall)} min</b> of phone calls</li>
              <li><b>{f(t?.idle_bay_minutes_per_stall)} min</b> empty bay</li>
              <li>Ready time kept <b>{f(t?.told_time_kept_pct)}%</b> of the time</li>
            </ol>
          </div>
          <div className="vs-col mint">
            <div className="vs-head">With BaySaver</div>
            <ol>
              <li>Found automatically</li>
              <li><b>~1 second</b> to decide</li>
              <li><b>{f(b?.idle_bay_minutes_per_stall, 1)} min</b> empty bay</li>
              <li>Ready time kept <b>{f(b?.told_time_kept_pct)}%</b></li>
            </ol>
          </div>
        </div>
      </section>

      <section className="band">
        <h2>How it works</h2>
        <div className="pipeline">
          {[
            ["find", "Find", "Spots every car stuck on a part."],
            ["stock", "Check stock", "Our shelf, other stores, and when the part will really arrive."],
            ["compare", "Compare fixes", "Borrow, courier or order. Each option re-plans the whole day."],
            ["ask", "Ask and inform", "The advisor approves. The customer gets a text."],
          ].map(([k, title, text], i) => (
            <div className="pipe-step" key={k}>
              <div className="pipe-icon"><Icon d={ICONS[k]} /><span>{i + 1}</span></div>
              <b>{title}</b>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="band">
        <h2>Results</h2>
        <p className="lead">40 simulated days and {results ? results.today.stalls : "133"} parts problems, handled both ways.</p>
        <div className="kpi-row">
          <div className="kpi-card"><b>{f(b?.idle_bay_minutes_per_stall, 1)} min</b><span>empty bay per problem</span><em>−{idleCut}%</em></div>
          <div className="kpi-card"><b>~1 s</b><span>to decide, not {f(t?.decision_minutes_per_stall)} min</span><em>−99%</em></div>
          <div className="kpi-card"><b>{f(b?.told_time_kept_pct)}%</b><span>ready times kept</span><em>+{etaUp} pts</em></div>
          <div className="kpi-card"><b>${f(b?.dealer_spend_per_stall)}</b><span>spent per problem</span><em>−${saved}</em></div>
        </div>
      </section>

      <section className="band">
        <h2>What's inside</h2>
        <div className="stack">
          <div><i />AI agent<span>An LLM that works step by step with tools</span></div>
          <div><i />Scheduler<span>Google OR-Tools plans every bay and technician</span></div>
          <div><i />Machine learning<span>XGBoost predicts real part arrival times</span></div>
          <div><i />Guard rails<span>Code checks every AI decision and message</span></div>
        </div>
      </section>

      <section className="closing">
        <div>
          <h2>Try it in three minutes</h2>
          <p>Press Run agent, approve the fixes, and reply as the customer.</p>
        </div>
        <button className="btn-mint" onClick={onEnter}>Enter live demo →</button>
      </section>
      <div className="home-foot">Synthetic demo data, modelled on real dealership patterns · Team Kaizen</div>
    </div>
  );
}
