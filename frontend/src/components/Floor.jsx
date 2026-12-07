import { LIFTS, EXPRESS, bayView, decisionLook } from "../lib/story.js";

// The shop seen from above: 8 lifts, the express lane, the parking lot and the parts van.
// `focus` is what the agent is working on right now: everything else dims.
export default function Floor({ state, decisionsByRo, focus, name, pending, onApprove, onOpenPhone }) {
  const stuckSet = new Set(state.stuck.map((c) => c.ro));
  const onBays = new Set();
  const tiles = (ids) =>
    ids.map((id) => {
      const v = bayView(state, id, decisionsByRo, stuckSet);
      if (v.ro) onBays.add(v.ro);
      return v;
    });
  const lifts = tiles(LIFTS);
  const express = tiles(EXPRESS);

  // Parking lot: stuck cars not on a lift, and decided cars that aren't on a bay right now.
  const lot = [];
  for (const c of state.stuck) if (!onBays.has(c.ro) && !c.on_lift) lot.push({ ro: c.ro, label: c.customer, job: `${c.vehicle} · needs ${c.part}`, tone: "stuck", badge: "Stuck", note: c.why });
  for (const d of Object.values(decisionsByRo)) {
    if (onBays.has(d.ro) || lot.some((x) => x.ro === d.ro)) continue;
    const car = state.board.find((b) => b.ro === d.ro);
    lot.push({ ro: d.ro, label: car?.customer || name(d.ro), job: car ? `${car.vehicle} · ${car.job}` : "", ...decisionLook(d, car) });
  }

  const dim = (ro) => focus.any && !(ro && focus.set.has(ro));
  const tile = (v) => (
    <div key={v.id || v.ro} className={`tile ${v.tone} ${v.ro && pending?.ro === v.ro ? "lit" : ""} ${dim(v.ro) ? "dim" : ""} ${v.ro && focus.set.has(v.ro) ? "lit" : ""}`}>
      {v.id && <span className="bay-id">{v.id}</span>}
      {v.empty ? (
        <div className="free">Free</div>
      ) : (
        <>
          <div className="car-ico">🚗</div>
          <div className="who">{v.label}</div>
          <div className="job">{v.job}</div>
          <div className="note">{v.note}</div>
          <span className="badge">{v.badge}</span>
          {v.approvable && (pending?.ro === v.ro
            ? <span className="mini working"><i className="spin" /> Approving…</span>
            : <button className="mini" disabled={!!pending} onClick={() => onApprove(v.ro)}>Approve</button>)}
          {v.replyable && <button className="mini ghost" onClick={() => onOpenPhone(v.ro)}>See message</button>}
        </>
      )}
    </div>
  );

  return (
    <div className={`floor ${focus.any ? "focusing" : ""}`}>
      <div className="floor-label">Repair bays (B1–B8 have lifts) · what each bay is doing now</div>
      <div className="lifts">{lifts.map(tile)}</div>
      <div className="floor-row">
        <div className="zone">
          <div className="floor-label">Express lane · quick jobs</div>
          <div className="express">{express.map(tile)}</div>
        </div>
        <div className="zone lot">
          <div className="floor-label">Parking lot · cars not on a bay</div>
          <div className="lot-cars">{lot.length ? lot.map(tile) : <div className="empty-lot">No cars waiting</div>}</div>
        </div>
        <div className="zone side">
          <div className="floor-label">Walk-in customers (no booking)</div>
          <div className={`walkins ${dim("walkins") ? "dim" : ""}`}>
            {state.walk_ins.waiting.length > 0 && <div className="wi-count">{state.walk_ins.waiting.length} waiting for a free slot</div>}
            {state.walk_ins.fitted.length > 0 && <div className="wi-fit">{state.walk_ins.fitted.length} fitted into gaps</div>}
            {!state.walk_ins.waiting.length && !state.walk_ins.fitted.length && <div className="muted">None yet</div>}
          </div>
          <div className="floor-label">Parts van · courier from our other stores</div>
          <div className={`van ${state.parts_runs.length ? "on" : ""}`}>
            {state.parts_runs.length ? state.parts_runs.map((r) => (
              <div key={r.store + r.leaves}>🚐 {r.store} · leaves {r.leaves}<div className="muted">{r.parts.join(", ")}</div></div>
            )) : <span className="muted">No runs booked</span>}
          </div>
        </div>
      </div>
    </div>
  );
}
