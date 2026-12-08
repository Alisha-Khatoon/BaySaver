import { useEffect, useRef } from "react";
import { money } from "../lib/story.js";
import { highlight } from "../lib/hl.jsx";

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
        <div className="agent-name"><span className={`pulse ${busy ? "on" : ""}`} /> Agent</div>
        <div className="agent-sub">{run ? (run.done ? `Finished · ${run.mode === "test" ? "guard-rail test" : run.result?.driver || run.mode}` : run.mode === "test" ? "Staged test running…" : "Working…") : "Ready"}</div>
      </div>
      <div className="agent-btns">
        {!stuckNow && !busy
          ? <div className="agent-done">✓ Agent complete · no cars stuck</div>
          : <button disabled={off || !state.stuck.length} onClick={() => onRun("auto")}>Run agent</button>}
        <button className="ghost" disabled={off || !state.stuck.length} onClick={() => onRun("fast")} title="Same steps, using fixed rules instead of the AI">Run without AI</button>
        <button className="ghost" disabled={off} onClick={onReset}>Reset day</button>
        <button className="guard-btn" disabled={off || !state.stuck.length} onClick={() => onRun("test")}
                title="A fake AI makes 6 mistakes on purpose. The real safety code blocks each one.">Test the guard rails</button>
      </div>
      {proposed > 0 && !busy && (
        <button className="approve-all" disabled={!!pending} onClick={onApproveAll}>{pending ? pending.label : `Approve all ${proposed}`}</button>
      )}
      <div className="log" ref={box}>
        {log.length === 0 && <div className="muted">The agent's steps show up here.</div>}
        {log.map((l, i) => (
          <div key={i} className={`log-line ${l.kind || ""} ${i === cursor ? "cur" : ""} ${i > cursor ? "later" : ""}`} onClick={() => onJump(i)}>
            <span className="n">{i + 1}</span><span>{l.tag && <span className={`tag ${l.tag.toLowerCase()}`}>{l.tag}</span>}{lead(l.caption)}</span>
          </div>
        ))}
      </div>
      <div className="today">
        <div className="today-title">Today</div>
        <div className="kpis">
          <Kpi v={stuckNow} l="cars stuck" tone={stuckNow ? "bad" : "good"} />
          <Kpi v={k.late_pickups} l="others delayed" tone={k.late_pickups ? "bad" : "good"} />
          <Kpi v={k.decisions_applied} l="fixes applied" />
          <Kpi v={k.customers_texted ?? k.awaiting_customer} l="customers texted" tip="Customers who got a message today: told their new ready time, or asked to agree to a change" />
          <Kpi v={money(k.walk_in_revenue)} l={`${k.walk_ins_fitted} walk-ins fitted`} tone={k.walk_in_revenue ? "good" : ""} />
          <Kpi v={money(k.true_cost_usd)} l="cost of fixes" tip="Parts + courier + loaner car + idle bay + a penalty for every broken promise and hour of delay" />
        </div>
      </div>
    </aside>
  );
}

// "Sarah: courier it from Store B." -> **Sarah:** courier it from Store B.
function lead(text = "") {
  const m = text.match(/^([A-Z][a-z]+(?: [A-Z]\.)?):\s/);
  return m ? <><b className="who-lead">{m[1]}:</b> {highlight(text.slice(m[0].length))}</> : highlight(text);
}

function Kpi({ v, l, tone = "", tip }) {
  return <div className={`kpi ${tone}`} title={tip}><b>{v}</b><span>{l}</span></div>;
}
