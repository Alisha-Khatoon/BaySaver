// Upcoming appointments: will the parts be here? (honest-ETA + likely-parts models)
export default function Bookings({ data }) {
  return (
    <>
      <div className="panel-title">Upcoming appointments <span className="muted">· parts checked before the customer arrives</span></div>
      <p className="muted intro-line">For every booked car, BaySaver predicts which parts the job needs and whether they'll arrive in time,
        then reserves or orders them today. Red = at risk, with what to do about it. (OEM = the carmaker's parts centre, QS = a faster local supplier.)</p>
      {!data && <div className="empty">Checking…</div>}
      {data && (
        <div className="stack">
          {data.at_risk.map((b) => (
            <div key={b.booking} className="booking risk">
              <div className="row">
                <b>{b.customer} · {b.vehicle}</b>
                <span className="badge bad" title="Chance the parts are here in time">{Math.round(b.readiness * 100)}% chance parts are in time</span>
              </div>
              <div className="muted">{b.when}</div>
              <ul>{b.actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </div>
          ))}
          {data.secured.map((b) => (
            <div key={b.booking} className="booking">
              <div className="row"><b>{b.customer ? `${b.customer} · ${b.vehicle}` : b.booking}</b><span className="badge good">parts secured</span></div>
              {b.when && <div className="muted">{b.when}</div>}
              <ul>{b.actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
