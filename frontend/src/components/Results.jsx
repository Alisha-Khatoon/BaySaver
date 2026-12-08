import { useEffect, useState } from "react";
import Models from "./Models.jsx";

// Results tab: one picture of the story (a bay's morning, before and after), four rings
// with the headline numbers, the model card, and the full table behind a button.

const ROWS = [
  { key: "idle_bay_minutes_per_stall", label: "Bay idle per stuck car", unit: " min", better: "low" },
  { key: "decision_minutes_per_stall", label: "Time to a decision", unit: " min", better: "low" },
  { key: "told_time_kept_pct", label: "Ready time we told came true", unit: "%", better: "high" },
  { key: "dealer_spend_per_stall", label: "Spend per stuck car", unit: "", money: true, better: "low" },
  { key: "promise_kept_pct", label: "Original promise kept", unit: "%", better: "high",
    note: "A late part can't arrive sooner. This only improves when the problem is caught a day early." },
];

// ---- A: one bay, two mornings --------------------------------------------------------------
// A 3-hour window: the car is worked on, the part is missing, the bay sits empty, work resumes.
const SPAN = 180, START = 60, RESUME = 115;      // minutes in the window (illustration scale)
function Morning({ t, b, on }) {
  const x = (m) => `${(m / SPAN) * 100}%`;
  const todayGap = RESUME - START;
  const ourGap = Math.max(4, (b.idle_bay_minutes_per_stall / t.idle_bay_minutes_per_stall) * todayGap);
  const cut = Math.round((1 - b.idle_bay_minutes_per_stall / t.idle_bay_minutes_per_stall) * 100);
  const Row = ({ label, children }) => (
    <div className="mrow"><div className="mlabel">{label}</div><div className="mtrack">{children}</div></div>
  );
  const Seg = ({ from, to, cls, text }) => (
    <div className={`mseg ${cls}`} style={{ left: x(from), width: x(to - from) }}>{text && <span>{text}</span>}</div>
  );
  return (
    <div className="panel morning">
      <div className="morning-head">
        <div>
          <h2>When a part is missing, the bay goes quiet</h2>
          <p className="muted">One repair bay, the same morning, handled two ways.</p>
        </div>
        <div className="big-cut"><b>−{cut}%</b><span>empty bay time</span></div>
      </div>
      <Row label="Today">
        <Seg from={0} to={START} cls="work" text="Repair" />
        <Seg from={START} to={RESUME} cls="empty" text={`${Math.round(t.idle_bay_minutes_per_stall)} min empty`} />
        <Seg from={RESUME} to={SPAN} cls="work" text="Repair resumes" />
      </Row>
      <Row label="With BaySaver">
        <Seg from={0} to={START} cls="work" text="Repair" />
        <div className="mseg empty grow" style={{ left: x(START), width: on ? x(ourGap) : x(todayGap) }} />
        <div className="mseg walk" style={{ left: x(START + ourGap), width: x(RESUME - START - ourGap), opacity: on ? 1 : 0 }}>
          <span>Walk-in fitted in</span>
        </div>
        <Seg from={RESUME} to={SPAN} cls="work" text="Repair resumes" />
      </Row>
      <div className="mlegend">
        <span><i className="work" />Car being repaired</span>
        <span><i className="empty" />Bay empty</span>
        <span><i className="walk" />Freed time used</span>
        <span className="muted">Decision: {Math.round(t.decision_minutes_per_stall)} min of calls → about 1 second</span>
      </div>
    </div>
  );
}

// ---- B: four rings --------------------------------------------------------------------------
const R = 34, C = 2 * Math.PI * R;
function Ring({ after, before, value, label, was, on }) {
  return (
    <div className="ring-card">
      <svg viewBox="0 0 90 90" width="96" height="96" aria-hidden="true">
        <circle cx="45" cy="45" r={R} className="ring-bg" />
        <circle cx="45" cy="45" r={R} className="ring-before" strokeDasharray={`${before * C} ${C}`} transform="rotate(-90 45 45)" />
        <circle cx="45" cy="45" r={R} className="ring-after" strokeDasharray={`${(on ? after : 0) * C} ${C}`} transform="rotate(-90 45 45)" />
      </svg>
      <div className="ring-value">{value}</div>
      <div className="ring-label">{label}</div>
      <div className="ring-was">{was}</div>
    </div>
  );
}

export default function Results({ data, models }) {
  const [on, setOn] = useState(false);          // play the animations once the tab opens
  const [more, setMore] = useState(false);
  useEffect(() => { const id = setTimeout(() => setOn(true), 250); return () => clearTimeout(id); }, []);
  if (!data) return <div className="panel muted">Loading results…</div>;

  const t = data.today, b = data.baysaver;
  const arms = [["Today (manual)", t, "a"], ["BaySaver", b, "b"], ["BaySaver + 7 AM check", data.baysaver_with_7am_check, "c"]];
  const fmt = (r, v) => r.key === "decision_minutes_per_stall" && v < 1 ? `${Math.max(1, Math.round(v * 60))} s`
    : (r.money ? `$${Math.round(v)}` : `${v < 1 && v > 0 ? v.toFixed(2) : Math.round(v * 10) / 10}${r.unit}`);

  return (
    <div className="results results-v2">
      <Morning t={t} b={b} on={on} />

      <div className="rings">
        <Ring on={on} before={t.told_time_kept_pct / 100} after={b.told_time_kept_pct / 100}
              value={`${Math.round(b.told_time_kept_pct)}%`} label="ready times kept" was={`was ${Math.round(t.told_time_kept_pct)}%`} />
        <Ring on={on} before={1} after={b.idle_bay_minutes_per_stall / t.idle_bay_minutes_per_stall}
              value={`${b.idle_bay_minutes_per_stall.toFixed(1)}m`} label="empty bay per problem" was={`was ${Math.round(t.idle_bay_minutes_per_stall)} min`} />
        <Ring on={on} before={1} after={0.02}
              value="~1 s" label="to decide" was={`was ${Math.round(t.decision_minutes_per_stall)} min`} />
        <Ring on={on} before={1} after={b.dealer_spend_per_stall / t.dealer_spend_per_stall}
              value={`$${Math.round(b.dealer_spend_per_stall)}`} label="spent per problem" was={`was $${Math.round(t.dealer_spend_per_stall)}`} />
      </div>
      <p className="rings-note">Grey ring = today. Green = with BaySaver. {data.days} simulated days, {t.stalls} parts problems, same days for both.</p>

      <div className="panel"><Models data={models} /></div>

      <div className="more">
        <button className="btn" onClick={() => setMore((m) => !m)}>{more ? "Hide the numbers" : "See all numbers"}</button>
      </div>
      {more && (
        <div className="panel">
          <div className="arms">
            <span><i className="sw a" /><b>Today:</b> the advisor phones around</span>
            <span><i className="sw b" /><b>BaySaver:</b> the agent decides</span>
            <span><i className="sw c" /><b>+ 7 AM check:</b> also checks tomorrow's parts each morning</span>
          </div>
          {ROWS.map((r) => {
            const max = Math.max(...arms.map(([, a]) => a?.[r.key] || 0)) || 1;
            return (
              <div key={r.key} className="res-row">
                <div className="res-label">{r.label} <span className="muted">({r.better === "low" ? "lower" : "higher"} is better)</span></div>
                {r.note && <div className="res-note">{r.note}</div>}
                {arms.filter(([, a]) => a).map(([name, a, cls]) => (
                  <div key={name} className="bar-line">
                    <span className="bar-name">{name}</span>
                    <span className="bar-track"><span className={`bar ${cls}`} style={{ width: `${Math.max(2, (a[r.key] / max) * 100)}%` }} /></span>
                    <span className="bar-val">{fmt(r, a[r.key])}</span>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
