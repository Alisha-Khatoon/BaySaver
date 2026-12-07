import Models from "./Models.jsx";

// 40-day simulation: today's manual process vs BaySaver, same days, same disruptions.
const ROWS = [
  { key: "idle_bay_minutes_per_stall", label: "Bay idle per stuck car", unit: " min", better: "low" },
  { key: "decision_minutes_per_stall", label: "Time to a decision", unit: " min", better: "low" },
  { key: "told_time_kept_pct", label: "Ready time we told came true", unit: "%", better: "high" },
  { key: "dealer_spend_per_stall", label: "Spend per stuck car", unit: "", money: true, better: "low" },
  { key: "promise_kept_pct", label: "Original promise kept", unit: "%", better: "high" },
];

export default function Results({ data, models }) {
  if (!data) return <div className="panel muted">Loading results…</div>;
  const arms = [["Today (manual)", data.today, "a"], ["BaySaver", data.baysaver, "b"], ["BaySaver + 7 AM check", data.baysaver_with_7am_check, "c"]];
  const fmt = (r, v) => r.key === "decision_minutes_per_stall" && v < 1 ? `${Math.max(1, Math.round(v * 60))} s` : (r.money ? `$${Math.round(v)}` : `${v < 1 && v > 0 ? v.toFixed(2) : Math.round(v * 10) / 10}${r.unit}`);
  return (
    <div className="results">
      <div className="panel">
        <h2>Simulation: {data.days} working days, {data.today.stalls} stuck cars</h2>
        <p className="muted">Same days, same disruptions, same scheduler for every arm. Only the way decisions are made changes.</p>
        {ROWS.map((r) => {
          const max = Math.max(...arms.map(([, a]) => a?.[r.key] || 0)) || 1;
          return (
            <div key={r.key} className="res-row">
              <div className="res-label">{r.label} <span className="muted">({r.better === "low" ? "lower" : "higher"} is better)</span></div>
              {arms.filter(([, a]) => a).map(([name, a, cls]) => (
                <div key={name} className="bar-line">
                  <span className="bar-name">{name}</span>
                  <span className="bar-track"><span className={`bar ${cls}`} style={{ width: `${Math.max(2, (a[r.key] / max) * 100)}%` }} /></span>
                  <span className="bar-val">{fmt(r, a[r.key])}</span>
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <div className="panel"><Models data={models} /></div>
    </div>
  );
}
