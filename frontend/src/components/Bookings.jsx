// Upcoming appointments: will the parts be here? (honest-ETA + likely-parts models)
export default function Bookings({ data }) {
  return (
    <>
      <div className="panel-title">Upcoming bookings <span className="muted">· caught before the customer arrives</span></div>
      {!data && <div className="empty">Checking…</div>}
      {data && (
        <div className="stack">
          {data.at_risk.map((b) => (
            <div key={b.booking} className="booking risk">
              <div className="row">
                <b>{b.booking} · {b.customer}</b>
                <span className="badge bad">{Math.round(b.readiness * 100)}% ready</span>
              </div>
              <div className="muted">{b.vehicle} · {b.when}</div>
              <ul>{b.actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </div>
          ))}
          {data.secured.map((b) => (
            <div key={b.booking} className="booking">
              <div className="row"><b>{b.booking}</b><span className="badge good">secured</span></div>
              <ul>{b.actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
