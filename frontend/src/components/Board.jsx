// The bay board: one row per bay, 7 AM to 6 PM. Each card is a repair order.
const DAY = 660; // minutes from 7:00 AM to 6:00 PM
const pct = (m) => `${(Math.max(0, Math.min(DAY, m)) / DAY) * 100}%`;
const HOURS = Array.from({ length: 12 }, (_, i) => i * 60);
const hourLabel = (m) => {
  const h = 7 + m / 60;
  return `${h > 12 ? h - 12 : h}${h >= 12 ? "p" : "a"}`;
};

import { useState } from "react";
import { highlight } from "../lib/hl.jsx";

const short = (c) => c.ro.replace(/^\D+-/, "#");          // "RO-1041" -> "#1041" for tiny blocks

export default function Board({ state, prevBoard }) {
  const [tip, setTip] = useState(null);                    // hovered car, shown in a dark tooltip
  const stuck = new Set(state.stuck.map((s) => s.ro));
  const before = new Map((prevBoard || []).map((b) => [b.ro, b]));
  const byBay = Object.fromEntries(state.bays.map((b) => [b.id, []]));
  state.board.forEach((c) => byBay[c.bay]?.push(c));
  const now = new Map(state.board.map((c) => [c.ro, c]));
  // Where the agent moved a car from: a dashed "ghost" in its old slot.
  const ghosts = prevBoard ? prevBoard.filter((o) => { const n = now.get(o.ro); return n && (n.bay !== o.bay || n.start !== o.start); }) : [];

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
              {ghosts.filter((g) => g.bay === bay.id).map((g) => (
                <div key={`ghost-${g.ro}`} className="car ghost" style={{ left: pct(g.start), width: pct(g.end - g.start) }}
                     title={`${g.customer} was here before the agent re-planned`} />
              ))}
              {byBay[bay.id].map((c) => {
                const old = before.get(c.ro);
                const changed = prevBoard && (!old || old.bay !== c.bay || old.start !== c.start);
                const cls = stuck.has(c.ro) ? "stuck" : c.status;
                return (
                  <div key={c.ro}
                       className={`car ${cls} ${c.late ? "late" : ""} ${changed ? "changed" : ""}`}
                       style={{ left: pct(c.start), width: pct(c.end - c.start) }}
                       onMouseEnter={(e) => setTip({ c, x: e.clientX, y: e.clientY })}
                       onMouseMove={(e) => setTip((t) => t && { ...t, x: e.clientX, y: e.clientY })}
                       onMouseLeave={() => setTip(null)}>
                    {changed && c.end - c.start >= 75 && <span className="ai-badge">✦ AI</span>}
                    {c.end - c.start < 50 ? <b>{short(c)}</b> : <><b>{c.customer.split(" ")[0]}</b> <span className="job-t">{c.job}</span></>}
                  </div>
                );
              })}
              <div className="now" style={{ left: pct(state.now) }}><span>{state.now_label}</span></div>
            </div>
          </div>
        ))}
      </div>
      {tip && (
        <div className="board-tip" style={{ left: Math.min(tip.x + 14, window.innerWidth - 280), top: tip.y + 16 }}>
          <div className="t-name">{tip.c.customer} <span className="t-ro">{tip.c.ro}</span></div>
          <div className="t-veh">{tip.c.vehicle}</div>
          <div className="t-job">{tip.c.job}</div>
          {tip.c.waiting_part && <div className="t-part">Waiting for {tip.c.waiting_part}</div>}
          <div className="t-time">{tip.c.start_label} – {tip.c.end_label} <span className="t-muted">· {tip.c.tech}</span></div>
          <div className="t-muted">Promised {tip.c.promised_label}{tip.c.lunch_pause ? " · pauses for lunch" : ""}</div>
        </div>
      )}
    </>
  );
}
