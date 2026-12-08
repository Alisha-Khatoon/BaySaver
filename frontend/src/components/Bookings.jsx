// Upcoming appointments: will the parts be here? (honest-ETA + likely-parts models)
// Supplier codes from the parts system, spelled out for people.
const plain = (a) => a.replace(/\bQS\b/g, "QuickSupply").replace(/\bOEM\b/g, "the carmaker");

export default function Bookings({ data }) {
  return (
    <>
      <div className="panel-title">Upcoming appointments <span className="muted">· parts checked before the customer arrives</span></div>
      <p className="muted intro-line">Parts for upcoming jobs, checked today. Red means the part may not arrive in time.</p>
      {!data && <div className="empty">Checking…</div>}
      {data && (
        <div className="stack">
          {data.at_risk.map((b) => (
            <div key={b.booking} className="booking risk">
              <div className="row">
                <b>{b.customer} · {b.vehicle}</b>
                <span className="badge bad" title="Chance the parts are here in time">{Math.round(b.readiness * 100)}% likely on time</span>
              </div>
              <div className="muted">{b.when}</div>
              <ul>{b.actions.map((a, i) => <li key={i}>{plain(a)}</li>)}</ul>
            </div>
          ))}
          {data.secured.map((b) => (
            <div key={b.booking} className="booking">
              <div className="row"><b>{b.customer ? `${b.customer} · ${b.vehicle}` : b.booking}</b><span className="badge good">parts secured</span></div>
              {b.when && <div className="muted">{b.when}</div>}
              <ul>{b.actions.map((a, i) => <li key={i}>{plain(a)}</li>)}</ul>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
