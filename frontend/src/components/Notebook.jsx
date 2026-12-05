import { useEffect, useRef } from "react";

// The agent's notebook: every tool call and thought, streamed live.
function brief(result) {
  if (!result) return "";
  if (result.error) return { text: result.error, bad: true };
  if (result.status) return `→ ${result.status.replaceAll("_", " ")}${result.ready ? `, ready ${result.ready}` : ""}`;
  if (result.engine_pick) return `→ ${result.options.length} options, engine pick ${result.engine_pick}`;
  if (result.stuck) return `→ ${result.stuck.length} stuck`;
  if (result.at_risk) return `→ ${result.at_risk.length} booking(s) at risk`;
  if (result.stock) return `→ ${Object.entries(result.stock).map(([k, v]) => `${k}: ${v}`).join(", ")}`;
  return "";
}

const ICON = { tool: "🔧", thought: "💭", check: "⚠️", llm_failed: "⚡", takeover: "↪️", finish: "✅", stopped: "⏹", escalate: "🙋" };

export default function Notebook({ steps, run }) {
  const end = useRef(null);
  useEffect(() => {
    // braces matter: an effect must return nothing (newer browsers return a Promise here)
    end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [steps.length]);

  return (
    <>
      <div className="panel-title">
        Agent notebook
        {run && <span className={`badge ${run.done ? "good" : "live"}`}>{run.done ? "done" : "live"}</span>}
        {run?.result && <span className="muted"> · driver: {run.result.driver}</span>}
      </div>
      {!run && <div className="empty">Press <b>Run agent</b>. Each step the agent takes appears here as it happens.</div>}
      <ol className="notebook">
        {steps.map((s, i) => {
          const b = s.kind === "tool" ? brief(s.result) : "";
          const text = s.summary || s.text || s.why || "";
          return (
            <li key={i} className={`step ${s.kind}`}>
              <span className="t">{(s.t_ms / 1000).toFixed(1)}s</span>
              <span className="icon">{ICON[s.kind] || "•"}</span>
              {s.kind === "tool" ? (
                <span>
                  <code>{s.tool}({Object.values(s.args || {}).filter((v) => typeof v === "string" && v.length < 20).join(", ")})</code>{" "}
                  <span className={b.bad ? "err" : "muted"}>{b.text || b}</span>
                </span>
              ) : (
                <span className="prose">{s.kind === "check" ? "Code check: " : ""}{text}</span>
              )}
            </li>
          );
        })}
        <div ref={end} />
      </ol>
      {run?.error && <div className="err">Run failed: {run.error}</div>}
      {run?.result?.fallback_reason && run.result.driver !== "llm" && (
        <div className="muted small">Why the playbook ran: {run.result.fallback_reason}</div>
      )}
    </>
  );
}
