// Cars that can't move because a part is missing. Empty = the agent did its job.
export default function StuckCars({ stuck }) {
  return (
    <>
      <div className="panel-title">Stuck cars <span className="badge bad">{stuck.length}</span></div>
      {stuck.length === 0 && <div className="empty good">Every car is moving again ✓</div>}
      <div className="stack">
        {stuck.map((c) => (
          <div key={c.ro} className="stuck-card">
            <div className="row">
              <b>{c.customer}</b>
              <span className="muted">{c.ro}</span>
            </div>
            <div>{c.vehicle}</div>
            <div className="why">Needs {c.part}: {c.why}</div>
            <div className="tags">
              {c.on_lift && <span className="tag warn">on a lift</span>}
              {c.safety && <span className="tag bad">safety</span>}
              <span className="tag">promised {c.promised}</span>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
