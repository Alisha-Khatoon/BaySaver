import { highlight } from "../lib/hl.jsx";
// Upcoming appointments: will the parts be here in time? Red = at risk, amber = wait and
// see (diagnosis jobs, don't buy yet), mint = part already secured.
const plain = (a) => a.replace(/\bQS\b/g, "QuickSupply").replace(/\bOEM\b/g, "the carmaker");

// "Switch AC-410 to QS: 75% chance in time" -> { label: "QuickSupply", pct: 75 }
function chip(a) {
  const pct = Number(a.match(/(\d+)%/)?.[1] ?? NaN);
  if (/move the appointment to (\w+)/i.test(a)) return { label: `Move to ${a.match(/move the appointment to (\w+)/i)[1]}`, pct: null };
  if (/QS/.test(a)) return { label: "Order from QuickSupply", pct };
  if (/OEM/.test(a)) return { label: "Order from the carmaker", pct };
  return { label: plain(a).split(/[(:]/)[0].trim(), pct: isNaN(pct) ? null : pct };
}

function kindOf(b) {
  const a = b.actions.join(" ");
  if (/soft-hold/i.test(a)) return { tone: "hold", badge: `${a.match(/(\d+)% likely/)?.[1] ?? "?"}% likely · wait and see` };
  if (/on our shelf/i.test(a)) return { tone: "ok", badge: "On our shelf" };
  if (/transfer|courier/i.test(a)) return { tone: "ok", badge: "Courier reserved" };
  return { tone: "ok", badge: "Parts secured" };
}
const shortAction = (a) => {
  const t = plain(a).replace(/^Soft-hold: /, "").replace(/^Reserve /, "Reserved ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

export default function Bookings({ data }) {
  return (
    <>
      <div className="panel-title">Upcoming appointments <span className="muted">· parts checked before the customer arrives</span></div>
      {!data && <div className="empty">Checking…</div>}
      {data && data.at_risk.map((b) => {
        const chips = b.actions.map(chip);
        const best = Math.max(...chips.map((c) => c.pct ?? -1));
        return (
          <div key={b.booking} className="bk-alert">
            <div className="bk-top">
              <div><div className="nm">{b.customer}</div><div className="veh">{b.vehicle}</div><div className="when">{b.when}</div></div>
              <span className="bk-badge risk">{Math.round(b.readiness * 100)}% on time · at risk</span>
            </div>
            <div className="bk-chips">
              {chips.map((c, i) => (
                <span key={i} className={`bk-chip ${c.pct === best ? "best" : ""}`}>
                  {c.pct === best && "★ "}{c.label}{c.pct != null && <b>{c.pct}%</b>}
                </span>
              ))}
            </div>
          </div>
        );
      })}
      {data && (
        <div className="bk-grid">
          {data.secured.map((b) => {
            const k = kindOf(b);
            return (
              <div key={b.booking} className={`bk-card ${k.tone}`}>
                <div className="bk-top">
                  <div><div className="nm">{b.customer || b.booking}</div>{b.vehicle && <div className="veh">{b.vehicle}</div>}{b.when && <div className="when">{b.when}</div>}</div>
                  <span className={`bk-badge ${k.tone}`}>{k.badge}</span>
                </div>
                <div className="bk-act">{highlight(b.actions.map(shortAction).join(" · "))}</div>
              </div>
            );
          })}
        </div>
      )}
      {data && <div className="bk-legend"><span><i className="risk" />At risk</span><span><i className="hold" />Diagnosis job: part not ordered yet</span><span><i className="ok" />Part secured</span></div>}
    </>
  );
}
