import { money, plainFix, etaNote } from "../lib/story.js";
import { highlight } from "../lib/hl.jsx";

// Pop-up cards that show the agent's evidence while it works.
export function StockCard({ card, name }) {
  return (
    <div className="overlay-card">
      <div className="oc-title">Where is {card.part}?</div>
      {Object.entries(card.stock).map(([store, n]) => (
        <div key={store} className="stock-row">
          <span>{store}</span>
          <span className="dots">{Array.from({ length: Math.max(n, 0) }, (_, i) => <i key={i} />)}{n === 0 && <em>none</em>}</span>
        </div>
      ))}
      {card.promised.length > 0 && <div className="oc-note">Ours are booked for {card.promised.map((r) => name(r).split(" ")[0]).join(" and ")}.</div>}
      {card.orders.map((o) => <div key={o.ro} className="oc-note warn">Open order: {o.status}. {o.note}</div>)}
    </div>
  );
}

export function OptionsCard({ card }) {
  const opts = card.options.slice(0, 3);
  return (
    <div className="overlay-card wide">
      <div className="oc-title">Ways to fix {card.customer?.split(" ")[0]}'s car</div>
      <div className="oc-sub">Engine pick: fewest broken promises, then lowest cost.</div>
      <div className="opts">
        {opts.map((o, i) => (
          <div key={o.id} className={`opt ${o.id === card.pick ? "pick" : ""}`}>
            <div className="opt-letter">{"ABC"[i]}</div>
            <div className="opt-title">{plainFix(o)}{etaNote(o) && <small>{etaNote(o)}</small>}</div>
            <div className="opt-facts">
              <span>Ready <b>{o.ready}</b></span>
              <span title="Parts, courier, loaner and idle bay, plus the cost of delays and broken promises">Cost <b>{money(o.true_cost_usd)}</b></span>
              <span className={o.broken_promises ? "bad" : "good"}>{o.broken_promises ? "Breaks the promise" : "Keeps the promise"}</span>
            </div>
            {o.id === card.pick && <div className="pick-tag">Engine pick</div>}
          </div>
        ))}
      </div>
      {card.options.length > 3 && <div className="oc-note">+{card.options.length - 3} more checked</div>}
    </div>
  );
}

export function Phone({ item, busy, onReply, onClose }) {
  const m = item.message;
  return (
    <div className="phone-wrap">
      <div className="phone">
        <div className="phone-top">{item.customer} · {m.delivery?.channel === "simulated" ? "on-screen demo" : `sent by ${m.delivery.channel} to ${m.delivery.to}`}</div>
        <div className="bubble">{highlight(m.text)}</div>
        {item.status === "awaiting_customer" ? (
          <div className="phone-actions">
            <span className="muted">Act as the customer:</span>
            <button disabled={busy} onClick={() => onReply(item.ro, 1)}>{busy ? "Sending…" : "Reply 1"}</button>
            <button className="ghost" disabled={busy} onClick={() => onReply(item.ro, 2)}>Reply 2</button>
          </div>
        ) : <div className="bubble me">{item.status === "applied" ? "1" : "2"}</div>}
        <button className="close" onClick={onClose}>✕</button>
      </div>
    </div>
  );
}

// A customer message the AI wrote with facts that aren't in the plan: never sent.
export function BadMessageCard({ card }) {
  return (
    <div className="overlay-card">
      <div className="oc-title">Message check</div>
      <div className="badmsg"><span className="stamp">BLOCKED</span>{card.text}</div>
      <div className="oc-note">The plan says <b>{card.ready || "later"}</b>, and nothing is free. This text is never sent.</div>
    </div>
  );
}
