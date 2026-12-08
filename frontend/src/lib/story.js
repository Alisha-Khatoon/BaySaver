// Turns the agent's real steps and the shop state into what the shop-floor screen shows.
// Nothing here decides anything: it only describes what the backend did.

export const LIFTS = ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8"];
export const EXPRESS = ["B9", "B10"];
const first = (name = "") => name.split(" ")[0];
// ["Grace", "Kevin", "Sam"] -> "Grace's, Kevin's and Sam's cars"; ["Sam"] -> "Sam's car"
const names = (xs) => xs.length === 1 ? `${xs[0]}'s car`
  : `${xs.slice(0, -1).map((x) => `${x}'s`).join(", ")} and ${xs[xs.length - 1]}'s cars`;

// --- one agent step -> caption, spotlight target and pop-up card ----------------------------
export function describe(step, ctx) {
  const r = step.result || {};
  const a = step.args || {};
  if (step.kind === "thought" && step.staged) return { caption: `🧪 ${step.text}`, kind: "staged" };
  if (step.kind === "thought") return { caption: step.text, kind: "thought" };
  if (step.kind === "guard")
    return step.blocked
      ? { caption: "🛡 Blocked: the message had a time and price that aren't in the plan. The customer gets the checked template instead.",
          kind: "guarded", card: { type: "badmsg", text: step.text, ready: step.ready } }
      : { caption: "Message checked: every time and price matches the plan.", kind: "done" };
  if (step.kind === "check") {
    const ros = (step.why || "").match(/RO-\d+/g) || [];
    if (/not finished/i.test(step.why || "") && ros.length)
      return { caption: `🛡 Guard rail: the AI tried to stop, but ${names(ros.map((r) => first(ctx.name(r))))} ${ros.length > 1 ? "are" : "is"} still stuck. Code sent it back to finish.`,
               kind: "warn", focusMany: ros };
    return { caption: `Code check: ${(step.why || "").replace(/RO-\d+/g, (r) => ctx.name(r))}`, kind: "warn" };
  }
  if (step.kind === "llm_failed") return { caption: "The AI service didn't answer. The rule-based playbook takes over.", kind: "warn" };
  if (step.kind === "takeover") return { caption: "The rule-based playbook takes over from exactly where the AI stopped, so no car is dropped.", kind: "warn" };
  if (step.kind === "finish" || step.kind === "stopped") return { caption: "Agent finished.", kind: "done" };
  if (step.kind !== "tool") return { caption: step.why || "" };
  if (r.error?.includes("already has a decision"))
    return { caption: `🛡 Blocked: the AI tried to decide ${first(ctx.name(a.ro))}'s car a second time.`, kind: "guarded", focus: a.ro };
  if (r.error?.includes("needs a reason"))
    return { caption: "🛡 Blocked: the AI overrode the engine without a reason. Overrides need a reason and an advisor's yes.", kind: "guarded", focus: a.ro };
  if (r.error?.includes("isn't one of the options"))
    return { caption: `🛡 Blocked: option "${a.option_id}" was never found and checked for ${first(ctx.name(a.ro))}'s car. Only checked options can be chosen.`, kind: "guarded", focus: a.ro };
  if (r.error) return { caption: `🛡 Blocked by code: ${r.error}`, kind: "guarded", focus: a.ro };

  switch (step.tool) {
    case "list_stuck_cars":
      return r.stuck?.length
        ? { caption: `${r.stuck.length} car${r.stuck.length > 1 ? "s are" : " is"} stuck waiting for parts.`, focusMany: r.stuck.map((c) => c.ro) }
        : { caption: "No cars left stuck." };
    case "check_part": {
      const promised = r.our_shelf_promised_to?.length ? ` (promised to ${r.our_shelf_promised_to.map((x) => ctx.name(x)).join(" and ")})` : "";
      return { caption: `Checking ${a.part} in every store${promised}.`, card: { type: "stock", part: a.part, stock: r.stock, promised: r.our_shelf_promised_to || [], orders: r.open_orders || [] } };
    }
    case "find_options":
      return { caption: `Comparing ${r.options?.length || 0} way${r.options?.length === 1 ? "" : "s"} to fix ${first(r.customer)}'s ${r.vehicle}. Each one re-plans the whole day.`,
               focus: a.ro, card: { type: "options", ro: a.ro, customer: r.customer, options: r.options || [], pick: r.engine_pick } };
    case "commit_option": {
      const who = first(r.customer || ctx.name(a.ro));
      const title = ctx.optionTitle(a.ro, a.option_id);
      if (r.status === "proposed") return { caption: `Proposed for ${who}: ${title}. Waiting for your one-tap approval.`, focus: a.ro };
      if (r.status === "applied") return { caption: `${who}: ${title}. Ready ${r.ready}.`, focus: a.ro };
      if (r.status === "awaiting_customer") return { caption: `${who} has to approve this change: message sent.`, focus: a.ro };
      if (r.status === "awaiting_advisor") return { caption: `${who}: the AI chose something else, so an advisor must decide.`, focus: a.ro, kind: "warn" };
      return { caption: `${who}: ${r.status}`, focus: a.ro };
    }
    case "check_upcoming_bookings":
      return { caption: `Looking ahead: ${r.at_risk?.length || 0} upcoming booking(s) at risk, ${r.secured?.length || 0} secured early.`, focus: "bookings" };
    default:
      return { caption: step.tool };
  }
}

// --- the floor: what is in each bay right now ----------------------------------------------
export function bayView(state, bayId, decisionsByRo, stuckSet) {
  const cars = state.board.filter((c) => c.bay === bayId).sort((x, y) => x.start - y.start);
  const now = state.now;
  const current = cars.find((c) => c.start <= now && now < c.end);
  const next = cars.find((c) => c.start > now);
  const car = current || next;
  if (!car) return { id: bayId, empty: true, label: "Free", note: "Nothing booked", tone: "free" };
  const d = decisionsByRo[car.ro];
  const v = { id: bayId, car, current: !!current, ro: car.ro, label: first(car.customer) + " " + (car.customer.split(" ")[1] || ""),
              job: `${car.vehicle} · ${car.job}`, note: current ? `Done ${car.end_label}` : `Next · starts ${car.start_label}`, tone: current ? "work" : "next" };
  if (car.walk_in) Object.assign(v, { tone: "walk", badge: "Walk-in", note: `Fitted into a gap at ${car.start_label}` });
  if (stuckSet.has(car.ro)) Object.assign(v, { tone: "stuck", badge: "Stuck", note: "No part: waiting for a fix" });
  if (d) Object.assign(v, decisionLook(d, car));
  if (!v.badge) v.badge = current ? "Working" : "Next";
  return v;
}

export function decisionLook(d, car) {
  const o = d.option || {};
  switch (d.status) {
    case "proposed": return { tone: "proposed", badge: "Proposed", note: `${o.title} · ready ${o.ready}`, approvable: true };
    case "awaiting_advisor": return { tone: "proposed", badge: "Needs advisor", note: o.title, approvable: true };
    case "applied": return { tone: "fixed", badge: "Fixed", note: `${shortTitle(o.title)} · ready ${car ? car.end_label : o.ready}` };
    case "awaiting_customer": return { tone: "ask", badge: "Asked", note: "Waiting for the customer's reply", replyable: true };
    case "advisor_callback": return { tone: "ask", badge: "Call back", note: "Customer asked for a call" };
    case "rejected": return { tone: "stuck", badge: "Rejected", note: "Run the agent again" };
    default: return {};
  }
}

export function shortTitle(t = "") {
  return t.replace(/ by courier.*/, "").replace(/; courier its replacement.*/, "").replace(/ \(.*\)$/, "");
}

export const money = (n) => `$${Math.round(n).toLocaleString()}`;
