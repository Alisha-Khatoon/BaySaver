// The first screen: what the problem is, what BaySaver does, and the measured results.
// Numbers come from /api/results (the 40-day simulation) when it has loaded.
export default function Home({ results, onEnter }) {
  const t = results?.today, b = results?.baysaver;
  const n = (v, d = 0) => (v == null ? "…" : Number(v).toFixed(d));
  const secs = (m) => (m == null ? "…" : m < 1 ? `~${Math.max(1, Math.round(m * 60))} s` : `${n(m)} min`);
  return (
    <div className="home">
      <section className="hero">
        <div>
          <div className="eyebrow">Tekion Tek-Qubit 2026 · Theme 1 · Team Kaizen</div>
          <h1>A part didn't arrive. BaySaver re-plans the day in seconds.</h1>
          <p>An AI agent for a car dealer's service department. It finds the fix, shows you the options, and asks before changing anything.</p>
          <div className="cta">
            <button className="btn-primary" onClick={onEnter}>Open the live demo →</button>
            <small>Takes 3 minutes</small>
          </div>
        </div>
        <div className="problem-card">
          <h3>What happens today</h3>
          <ol>
            <li>The car is on the lift. The part is <b>missing or wrong</b>.</li>
            <li>The advisor spends <b>45 minutes</b> on the phone.</li>
            <li>The bay sits <b>empty for an hour</b>.</li>
            <li>The customer gets a <b>guessed</b> ready time.</li>
          </ol>
        </div>
      </section>

      <h2>How BaySaver works</h2>
      <div className="flow">
        <div><span className="n">1</span><b>Find</b>Spots every car stuck on a part.</div>
        <div><span className="n">2</span><b>Check stock</b>Our shelf, other stores, open orders, and when the part will really arrive.</div>
        <div><span className="n">3</span><b>Compare fixes</b>Borrow, courier or order. Each one re-plans the whole day.</div>
        <div><span className="n">4</span><b>Ask and inform</b>You approve in one tap. The customer gets a text.</div>
      </div>

      <h2>Results</h2>
      <p className="lead">40 simulated days, {results ? results.today.stalls : "133"} parts problems, same days for both. Crossed out = today.</p>
      <div className="stats">
        <div className="stat"><b>{n(b?.idle_bay_minutes_per_stall, 1)} min</b><span><s>{n(t?.idle_bay_minutes_per_stall)} min</s>bay left empty</span></div>
        <div className="stat"><b>{secs(b?.decision_minutes_per_stall)}</b><span><s>{n(t?.decision_minutes_per_stall)} min</s>to decide</span></div>
        <div className="stat"><b>{n(b?.told_time_kept_pct)}%</b><span><s>{n(t?.told_time_kept_pct)}%</s>ready times kept</span></div>
        <div className="stat"><b>${n(b?.dealer_spend_per_stall)}</b><span><s>${n(t?.dealer_spend_per_stall)}</s>spent per problem</span></div>
      </div>

      <h2>What's inside</h2>
      <div className="inside">
        <div><b>AI agent</b>An LLM that uses tools step by step.</div>
        <div><b>Scheduler</b>Google OR-Tools plans every bay and technician.</div>
        <div><b>ML</b>XGBoost predicts real part arrival times.</div>
        <div><b>Guard rails</b>Code checks every AI decision and message.</div>
      </div>

      <div className="guide">
        <ol>
          <li>Press <b>Run agent</b> and watch.</li>
          <li><b>Approve</b> the fixes.</li>
          <li>Reply as the <b>customer</b>.</li>
          <li>Try <b>Test the guard rails</b>.</li>
        </ol>
        <button className="btn-primary" onClick={onEnter}>Open the live demo →</button>
      </div>
      <div className="home-foot">
        Demo data is made up, based on real dealership patterns.
      </div>
    </div>
  );
}
