// Top bar: who/when, the headline numbers, and the three demo buttons.
export default function Header({ state, running, onRun, onReset }) {
  const k = state.kpis;
  const chips = [
    { label: "Cars stuck", value: k.cars_stuck, tone: k.cars_stuck ? "bad" : "good" },
    { label: "Late pickups", value: k.late_pickups, tone: k.late_pickups ? "bad" : "good" },
    { label: "Decisions applied", value: k.decisions_applied },
    { label: "Waiting on customer", value: k.awaiting_customer, tone: k.awaiting_customer ? "warn" : "" },
    { label: "Courier runs", value: k.courier_runs },
    { label: "True cost", value: `$${k.true_cost_usd}` },
  ];
  return (
    <header className="header">
      <div className="brand">
        <div className="logo">B</div>
        <div>
          <div className="brand-name">BaySaver</div>
          <div className="brand-sub">{state.dealer} · Service drive</div>
        </div>
        <div className="clock" title="Demo time">{state.now_label}</div>
      </div>
      <div className="kpis">
        {chips.map((c) => (
          <div key={c.label} className={`kpi ${c.tone || ""}`}>
            <div className="kpi-value">{c.value}</div>
            <div className="kpi-label">{c.label}</div>
          </div>
        ))}
      </div>
      <div className="actions">
        <button className="primary" disabled={running || !k.cars_stuck} onClick={() => onRun("auto")}>
          {running ? "Agent working…" : "Run agent"}
        </button>
        <button disabled={running || !k.cars_stuck} onClick={() => onRun("fast")}
                title="Same decisions via the rule-based playbook (~2 s). Use if Wi-Fi or the AI is slow.">
          Fast mode
        </button>
        <button className="ghost" disabled={running} onClick={onReset}>Reset</button>
      </div>
    </header>
  );
}
