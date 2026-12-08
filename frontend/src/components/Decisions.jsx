import { highlight } from "../lib/hl.jsx";
// What the agent decided, the SMS each customer got, and the human buttons:
// "customer replies 1/2" (simulates their text back) and advisor approve/reject.
const STATUS = {
  applied: ["Applied", "good"],
  awaiting_customer: ["Waiting for customer", "warn"],
  awaiting_advisor: ["Needs advisor approval", "warn"],
  advisor_callback: ["Advisor to call", "warn"],
  rejected: ["Rejected", "bad"],
};
const CONSENT = { auto: ["No approval needed", "c-grey"], auto_notify: ["Customer notified", "c-grey"],
                  ask: ["Customer must agree", "c-amber"], customer_approved: ["Customer agreed ✓", "c-mint"] };

export default function Decisions({ decisions, onReply, onDecide }) {
  return (
    <>
      <div className="panel-title">Decisions and customer messages</div>
      {decisions.length === 0 && (
        <div className="empty">No decisions yet. Every option is planned by the solver, checked by the
          validator and priced by true cost before the agent may commit it.</div>
      )}
      <div className="dec-grid">
        {decisions.map((d, i) => {
          const [label, tone] = STATUS[d.status] || [d.status, ""];
          const o = d.option;
          return (
            <div key={i} className="decision">
              <div className="row">
                <div><div className="nm">{d.customer || d.ro}</div><div className="ro">{d.ro}</div></div>
                <span className={`badge ${tone}`}>{label}</span>
              </div>
              <div className="opt">{highlight(o.title)}</div>
              <div className="facts">
                <span>Ready <b className="when-i">{o.ready}</b></span> · <span>Cost <b className="money">${o.true_cost_usd}</b></span> ·{" "}
                <span className={o.broken_promises ? "promise-bad" : "promise-ok"}>{o.broken_promises ? "Breaks the promise" : "Keeps the promise"}</span>
                {" "}<span className={`cpill ${(CONSENT[d.consent] || [])[1] || "c-grey"}`}>{(CONSENT[d.consent] || [d.consent])[0]}</span>
              </div>
              {d.status === "awaiting_advisor" && d.reason && <div className="muted small">AI's reason: {d.reason}</div>}
              {d.message && (
                <div className="sms">
                  <div className="sms-head">
                    Text to customer
                    <span className={`tag ${d.message.by === "llm" ? "ai" : ""}`}>
                      {d.message.by === "llm" ? "written by AI · fact-checked" : "template"}
                    </span>
                  </div>
                  <div className="sms-body">{highlight(d.message.text)}</div>
                </div>
              )}
              {d.status === "awaiting_customer" && (
                <div className="btns">
                  <button className="primary small" onClick={() => onReply(d.ro, 1)}>Customer replies “1”</button>
                  <button className="small" onClick={() => onReply(d.ro, 2)}>Customer replies “2”</button>
                </div>
              )}
              {d.status === "awaiting_advisor" && (
                <div className="btns">
                  <button className="primary small" onClick={() => onDecide(d.ro, true)}>Approve</button>
                  <button className="small" onClick={() => onDecide(d.ro, false)}>Reject</button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}
