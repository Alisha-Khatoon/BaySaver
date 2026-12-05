// The bay board: one row per bay, 7 AM to 6 PM. Each card is a repair order.
const DAY = 660; // minutes from 7:00 AM to 6:00 PM
const pct = (m) => `${(Math.max(0, Math.min(DAY, m)) / DAY) * 100}%`;
const HOURS = Array.from({ length: 12 }, (_, i) => i * 60);
const hourLabel = (m) => {
  const h = 7 + m / 60;
  return `${h > 12 ? h - 12 : h}${h >= 12 ? "p" : "a"}`;
};

export default function Board({ state, prevBoard }) {
  const stuck = new Set(state.stuck.map((s) => s.ro));
  const before = new Map((prevBoard || []).map((b) => [b.ro, b]));
  const byBay = Object.fromEntries(state.bays.map((b) => [b.id, []]));
  state.board.forEach((c) => byBay[c.bay]?.push(c));

  return (
    <>
      <div className="panel-title">
        Bay board <span className="muted">· today · {state.board.length} cars</span>
        <div className="legend">
          <span className="dot done" /> done <span className="dot in_progress" /> in progress
          <span className="dot upcoming" /> upcoming <span className="dot stuck" /> waiting for part
          <span className="dot changed" /> changed by agent
        </div>
      </div>
      <div className="board">
        <div className="board-row axis">
          <div className="bay-label" />
          <div className="lane">
            {HOURS.map((m) => (
              <span key={m} className="hour" style={{ left: pct(m) }}>{hourLabel(m)}</span>
            ))}
          </div>
        </div>
        {state.bays.map((bay) => (
          <div key={bay.id} className="board-row">
            <div className="bay-label">
              {bay.id}
              <small>{bay.type === "express" ? "express" : "lift"}</small>
            </div>
            <div className="lane">
              {HOURS.map((m) => <span key={m} className="gridline" style={{ left: pct(m) }} />)}
              {(state.blocks || []).filter((b) => b.bay === bay.id).map((b) => (
                <div key={b.label} className="block" title={b.label}
                     style={{ left: pct(b.start), width: pct(b.end - b.start) }} />
              ))}
              {byBay[bay.id].map((c) => {
                const old = before.get(c.ro);
                const changed = prevBoard && (!old || old.bay !== c.bay || old.start !== c.start);
                const cls = stuck.has(c.ro) ? "stuck" : c.status;
                return (
                  <div key={c.ro}
                       className={`car ${cls} ${c.late ? "late" : ""} ${changed ? "changed" : ""}`}
                       style={{ left: pct(c.start), width: pct(c.end - c.start) }}
                       title={`${c.ro} · ${c.customer} · ${c.vehicle}\n${c.job}\n${c.start_label}–${c.end_label} with ${c.tech}` +
                              `\npromised ${c.promised_label}${c.lunch_pause ? "\n(pauses for the tech's lunch)" : ""}`}>
                    <b>{c.customer.split(" ")[0]}</b> {c.job}
                  </div>
                );
              })}
              <div className="now" style={{ left: pct(state.now) }}><span>{state.now_label}</span></div>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
