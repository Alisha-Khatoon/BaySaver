import { useEffect, useRef } from "react";
import { money } from "../lib/story.js";

// Right-hand column: run buttons, the live log (current step lit) and today's numbers.
export default function AgentPanel({ state, log, cursor, run, busy, pending, onRun, onReset, onJump, onApproveAll }) {
  const k = state.kpis;
  const box = useRef(null);
  useEffect(() => {
    // Scroll only the log box (scrollIntoView would also scroll the whole page).
    const el = box.current?.querySelector(".cur");
    if (el) box.current.scrollTo({ top: el.offsetTop - box.current.clientHeight / 2, behavior: "smooth" });
  }, [cursor]);
  const latest = Object.values(Object.fromEntries(state.decisions.map((d) => [d.ro, d])));   // one per car
  const waiting = latest.filter((d) => d.status === "proposed" || d.status === "awaiting_advisor");
  const proposed = waiting.length;
  // A car is "stuck" until a fix is actually approved: stuck list + proposals, each car once.
  const stuckNow = new Set([...state.stuck.map((c) => c.ro), ...waiting.map((d) => d.ro)]).size;
  const off = busy || !!pending;

  return (
    <aside className="agent">
      <div className="agent-head">
        <div className="agent-name"><span className={`pulse ${busy ? "on" : ""}`} /> BaySaver agent</div>
        <div className="agent-sub">{run ? (run.done ? `Finished · ${run.mode === "test" ? "guard-rail test" : run.result?.driver || run.mode}` : run.mode === "test" ? "Staged test running…" : "Working…") : "Ready"}</div>
      </div>
      <div className="agent-btns">
        <button disabled={off || !state.stuck.length} onClick={() => onRun("auto")}>▶ Run agent</button>
        <button className="ghost" disabled={off || !state.stuck.length} onClick={() => onRun("fast")} title="Same tools, driven by fixed rules instead of the AI (a backup if the AI service is down)">Run without AI</button>
        <button className="ghost" disabled={off} onClick={onReset}>Reset day</button>
        <button className="guard-btn" disabled={off || !state.stuck.length} onClick={() => onRun("test")}
                title="A staged AI makes 6 typical mistakes on purpose; watch the real safety code block each one">🛡 Test the guard rails</button>
      </div>
      {proposed > 0 && !busy && (
        <button className="approve-all" disabled={!!pending} onClick={onApproveAll}>{pending ? pending.label : `✓ Approve all ${proposed} proposals`}</button>
      )}
      <div className="log" ref={box}>
        {log.length === 0 && <div className="muted">Press Run agent. Every step appears here as it happens.</div>}
        {log.map((l, i) => (
          <div key={i} className={`log-line ${l.kind || ""} ${i === cursor ? "cur" : ""} ${i > cursor ? "later" : ""}`} onClick={() => onJump(i)}>
            <span className="n">{i + 1}</span>{l.caption}
          </div>
        ))}
      </div>
      <div className="today">
        <div className="today-title">Today so far</div>
        <div className="kpis">
          <Kpi v={stuckNow} l="cars stuck" tone={stuckNow ? "bad" : "good"} />
          <Kpi v={k.late_pickups} l="other customers delayed" tone={k.late_pickups ? "bad" : "good"} />
          <Kpi v={k.decisions_applied} l="fixes applied" />
          <Kpi v={k.customers_texted ?? k.awaiting_customer} l="customers texted" tip="Customers who got a message today: told their new ready time, or asked to agree to a change" />
          <Kpi v={money(k.walk_in_revenue)} l={`${k.walk_ins_fitted} walk-ins fitted`} tone={k.walk_in_revenue ? "good" : ""} />
          <Kpi v={money(k.true_cost_usd)} l="cost of fixes (incl. delays)" tip="Parts + courier + loaner car + idle bay + a penalty for every broken promise and hour of delay" />
        </div>
      </div>
    </aside>
  );
}

function Kpi({ v, l, tone = "", tip }) {
  return <div className={`kpi ${tone}`} title={tip}><b>{v}</b><span>{l}</span></div>;
}
