import { useEffect, useRef } from "react";
import { money } from "../lib/story.js";

// Right-hand column: run buttons, the live log (current step lit) and today's numbers.
export default function AgentPanel({ state, log, cursor, run, busy, onRun, onReset, onJump, onApproveAll }) {
  const k = state.kpis;
  const box = useRef(null);
  useEffect(() => {
    const el = box.current?.querySelector(".cur");
    if (el) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [cursor]);
  const proposed = state.decisions.filter((d) => d.status === "proposed" || d.status === "awaiting_advisor").length;

  return (
    <aside className="agent">
      <div className="agent-head">
        <div className="agent-name"><span className={`pulse ${busy ? "on" : ""}`} /> BaySaver agent</div>
        <div className="agent-sub">{run ? (run.done ? `Finished · ${run.result?.driver || run.mode}` : "Working…") : "Ready"}</div>
      </div>
      <div className="agent-btns">
        <button disabled={busy || !state.stuck.length} onClick={() => onRun("auto")}>▶ Run agent</button>
        <button className="ghost" disabled={busy || !state.stuck.length} onClick={() => onRun("fast")} title="Rule-based playbook, no AI call">Fast mode</button>
        <button className="ghost" disabled={busy} onClick={onReset}>Reset day</button>
      </div>
      {proposed > 0 && !busy && (
        <button className="approve-all" onClick={onApproveAll}>✓ Approve all {proposed} proposals</button>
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
          <Kpi v={k.cars_stuck + proposed} l="cars stuck" tone={k.cars_stuck + proposed ? "bad" : "good"} />
          <Kpi v={k.late_pickups} l="others made late" tone={k.late_pickups ? "bad" : "good"} />
          <Kpi v={k.decisions_applied} l="fixes applied" />
          <Kpi v={k.awaiting_customer} l="asked customers" />
          <Kpi v={money(k.walk_in_revenue)} l={`${k.walk_ins_fitted} walk-ins fitted`} tone={k.walk_in_revenue ? "good" : ""} />
          <Kpi v={money(k.true_cost_usd)} l="true cost of fixes" />
        </div>
      </div>
    </aside>
  );
}

function Kpi({ v, l, tone = "" }) {
  return <div className={`kpi ${tone}`}><b>{v}</b><span>{l}</span></div>;
}
