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
  if (step.kind === "thought" && step.staged) return { caption: step.text, kind: "staged", tag: "TEST" };
  if (step.kind === "thought") return { caption: shortThought(step.text), kind: "thought" };
  if (step.kind === "guard")
    return step.blocked
      ? { caption: "Blocked: the text had a time and price that aren't in the plan.",
          kind: "guarded", tag: "BLOCKED", card: { type: "badmsg", text: step.text, ready: step.ready } }
      : { caption: "Message checked against the plan.", kind: "done" };
  if (step.kind === "check") {
    const ros = (step.why || "").match(/RO-\d+/g) || [];
    if (/not finished/i.test(step.why || "") && ros.length)
      return { caption: `Caught: the AI tried to stop with ${names(ros.map((r) => first(ctx.name(r))))} still stuck.`,
               kind: "warn", tag: "CHECK", focusMany: ros };
    return { caption: `Code check: ${(step.why || "").replace(/RO-\d+/g, (r) => ctx.name(r))}`, kind: "warn" };
  }
  if (step.kind === "llm_failed") {
    const why = step.why || "";
    const reason = /per day/.test(why) ? "The AI's free daily quota is used up"
      : /429/.test(why) ? "The AI service is busy (too many requests this minute)"
      : /no API key/.test(why) ? "No AI key is set up here"
      : /reach/.test(why) ? "Couldn't reach the AI service" : "The AI service didn't answer";
    return { caption: `${reason}. The backup playbook takes over from the same point.`, kind: "warn", tag: "CHECK" };
  }
  if (step.kind === "takeover") return { caption: "The backup playbook finishes the rest.", kind: "warn", tag: "CHECK" };
  if (step.kind === "finish" || step.kind === "stopped") return { caption: "Agent finished.", kind: "done" };
  if (step.kind !== "tool") return { caption: step.why || "" };
  if (r.error?.includes("already has a decision"))
    return { caption: `Blocked: the AI tried to decide ${first(ctx.name(a.ro))}'s car twice.`, kind: "guarded", tag: "BLOCKED", focus: a.ro };
  if (r.error?.includes("needs a reason"))
    return { caption: "Blocked: the AI overruled the engine without saying why.", kind: "guarded", tag: "BLOCKED", focus: a.ro };
  if (r.error?.includes("isn't one of the options"))
    return { caption: `Blocked: option "${a.option_id}" was never checked.`, kind: "guarded", tag: "BLOCKED", focus: a.ro };
  if (r.error) return { caption: `Blocked: ${r.error}`, kind: "guarded", tag: "BLOCKED", focus: a.ro };

  switch (step.tool) {
    case "list_stuck_cars":
      return r.stuck?.length
        ? { caption: `${r.stuck.length} car${r.stuck.length > 1 ? "s are" : " is"} stuck waiting for parts.`, focusMany: r.stuck.map((c) => c.ro) }
        : { caption: "No cars left stuck.", kind: "done" };
    case "check_part": {
      return { caption: `Looking for ${a.part} in every store.`, card: { type: "stock", part: a.part, stock: r.stock, promised: r.our_shelf_promised_to || [], orders: r.open_orders || [] } };
    }
    case "find_options":
      return { caption: `${r.options?.length || 0} way${r.options?.length === 1 ? "" : "s"} to fix ${first(r.customer)}'s car. Each one re-plans the day.`,
               focus: a.ro, card: { type: "options", ro: a.ro, customer: r.customer, options: r.options || [], pick: r.engine_pick } };
    case "commit_option": {
      const who = first(r.customer || ctx.name(a.ro));
      const title = ctx.optionPlain(a.ro, a.option_id);
      if (r.status === "proposed") return { caption: `${who}: ${title}. Needs your OK.`, focus: a.ro };
      if (r.status === "applied") return { caption: `${who}: ${title}. Ready ${r.ready}.`, focus: a.ro };
      if (r.status === "awaiting_customer") return { caption: `${who}'s ready time changes, so we texted to ask.`, focus: a.ro };
      if (r.status === "awaiting_advisor") return { caption: `${who}: the AI disagreed with the engine. An advisor decides.`, focus: a.ro, kind: "warn" };
      return { caption: `${who}: ${r.status}`, focus: a.ro };
    }
    case "check_upcoming_bookings":
      return { caption: `Checked upcoming bookings: ${r.at_risk?.length || 0} at risk.`, focus: "bookings" };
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
  if (!car) return { id: bayId, empty: true, label: "Free", note: "", tone: "free" };
  const d = decisionsByRo[car.ro];
  const v = { id: bayId, car, current: !!current, ro: car.ro, label: first(car.customer) + " " + (car.customer.split(" ")[1] || ""),
              vehicle: car.vehicle, job: car.job, note: current ? `Done ${car.end_label}` : `Next · starts ${car.start_label}`, tone: current ? "work" : "next" };
  if (car.walk_in) Object.assign(v, { tone: "walk", badge: "Walk-in", note: `Fitted in at ${car.start_label}` });
  if (stuckSet.has(car.ro)) Object.assign(v, { tone: "stuck", badge: "Stuck", note: "Part missing" });
  if (d) Object.assign(v, decisionLook(d, car));
  if (!v.badge) v.badge = current ? "Working" : "Next";
  return v;
}

export function decisionLook(d, car) {
  const o = d.option || {};
  switch (d.status) {
    case "proposed": return { tone: "proposed", badge: "Needs OK", note: `${plainFix(o)} · ready ${o.ready}`, approvable: true };
    case "awaiting_advisor": return { tone: "proposed", badge: "Advisor", note: plainFix(o), approvable: true };
    case "applied": return { tone: "fixed", badge: "Fixed", note: `${plainFix(o)} · ready ${car ? car.end_label : o.ready}` };
    case "awaiting_customer": return { tone: "ask", badge: "Asked", note: "Waiting for reply", replyable: true };
    case "advisor_callback": return { tone: "ask", badge: "Call back", note: "Wants a phone call" };
    case "rejected": return { tone: "stuck", badge: "Rejected", note: "Run the agent again" };
    default: return {};
  }
}

export function shortTitle(t = "") {
  return t.replace(/ by courier.*/, "").replace(/; courier its replacement.*/, "").replace(/ \(.*\)$/, "");
}

export const money = (n) => `$${Math.round(n).toLocaleString()}`;

// Which of the four stages a step belongs to: Find, Check stock, Compare fixes, Propose.
export const STAGES = ["Find stuck cars", "Check stock", "Compare fixes", "Propose"];
export function stageOf(step) {
  return { list_stuck_cars: 0, check_part: 1, find_options: 2, commit_option: 3 }[step?.tool] ?? null;
}

// Short, plain names for fixes: "Courier it from Store B" instead of the engine's long title.
export function plainFix(o = {}) {
  const [kind, , , store] = (o.key || "").split("|");
  const where = store ? store.replace("STORE_", "Store ") : "another store";
  const supplier = (o.title || "").match(/Order from ([^(]+)/)?.[1]?.trim();
  return { BORROW: "Borrow the part from a later job", TRANSFER: `Courier it from ${where}`,
           ORDER: supplier ? `Order from ${supplier}` : "Order it", RUSH: "Rush order",
           BACKORDER: "Wait for the backorder", ALT_SHELF: "Use a part from our shelf" }[kind] || shortTitle(o.title);
}
// "quoted 2d, honest 3.5d" -> "Supplier says 2 days, our model says 3.5"
export function etaNote(o = {}) {
  const m = (o.title || "").match(/quoted ([\d.]+)d, honest ([\d.]+)d/);
  return m ? `Supplier says ${m[1]} day${m[1] === "1" ? "" : "s"}, our model says ${m[2]}` : "";
}
function shortThought(t = "") {
  const one = t.split(/(?<=[.!?])\s/)[0];
  return one.length > 140 ? one.slice(0, 137) + "…" : one;
}
