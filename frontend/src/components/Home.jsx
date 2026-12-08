// Overview page, Tekion-style: one headline, one picture, three numbers, four words.

const Icon = ({ d }) => (
  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
);
const STEPS = [
  ["Find", <><circle cx="11" cy="11" r="6.5" /><path d="M20 20l-4.2-4.2" /></>],
  ["Check stock", <><path d="M3.5 8 12 3.5 20.5 8v8L12 20.5 3.5 16z" /><path d="M3.5 8 12 12.5 20.5 8M12 12.5v8" /></>],
  ["Compare fixes", <><path d="M4 7h11M4 17h16" /><circle cx="18" cy="7" r="2.5" /><circle cx="8" cy="17" r="2.5" /></>],
  ["Ask and inform", <><path d="M4 5.5h16v10H9l-5 4z" /><path d="M8.5 10.5l2 2 4-4" /></>],
];

// A tiny shop floor that tells the story on a loop: a car gets stuck, BaySaver fixes it,
// a walk-in takes the freed time.
function FloorArt() {
  const narrow = typeof window !== "undefined" && window.matchMedia("(max-width: 820px)").matches;
  // phones: 2 x 2 bays, bigger; desktop: one row
  const pos = narrow ? [[0, 40], [170, 40], [0, 150], [170, 150]] : [[10, 40], [185, 40], [360, 40], [535, 40]];
  const box = (i, body) => <g transform={`translate(${pos[i][0]},${pos[i][1]})`}>{body}</g>;
  const base = (title) => (<><rect className="bay-box" width="150" height="96" rx="10" /><text className="bay-t" x="16" y="74">{title}</text></>);
  return (
    <svg className={`floor-art ${narrow ? "narrow" : ""}`} viewBox={narrow ? "0 0 320 256" : "0 0 700 150"} role="img"
         aria-label="A car stuck on a missing part gets fixed, and a walk-in fills the freed bay">
      {box(0, <g className="b-work">{base("Bay 1")}<rect className="car-body" x="22" y="26" width="58" height="26" rx="8" /><text className="bay-s" x="16" y="88">Repair</text></g>)}
      {box(1, <g className="b-stuck">{base("Bay 2")}<rect className="car-body" x="22" y="26" width="58" height="26" rx="8" />
        <text className="bay-s s-missing" x="16" y="88">Part missing</text><text className="bay-s s-fixed" x="16" y="88">Fixed · part by courier</text></g>)}
      {box(2, <g className="b-work">{base("Bay 3")}<rect className="car-body" x="22" y="26" width="58" height="26" rx="8" /><text className="bay-s" x="16" y="88">Repair</text></g>)}
      {box(3, <g className="b-free">{base("Bay 4")}<rect className="car-body walkin" x="22" y="26" width="58" height="26" rx="8" />
        <text className="bay-s s-empty" x="16" y="88">Empty</text><text className="bay-s walk-label" x="16" y="88">Walk-in fitted in</text></g>)}
      <g className="ai-chip" transform={narrow ? "translate(85,2)" : "translate(205,2)"}>
        <rect width="150" height="26" rx="13" /><text x="75" y="17" textAnchor="middle">Re-planned in ~1 s</text>
      </g>
    </svg>
  );
}

export default function Home({ results, onEnter, onResults }) {
  const t = results?.today, b = results?.baysaver;
  const idleCut = t && b ? Math.round((1 - b.idle_bay_minutes_per_stall / t.idle_bay_minutes_per_stall) * 100) : 83;
  const kept = b ? Math.round(b.told_time_kept_pct) : 99;
  return (
    <div className="home home-v2">
      <section className="hero2">
        <div className="eyebrow">Service AI · Parts delay recovery</div>
        <h1>A part didn't arrive.<br /><span className="brand-word">BaySaver</span> fixes the day in seconds.</h1>
        <p>An AI agent that re-plans the service floor when a car gets stuck waiting for a part.</p>
        <div className="cta center">
          <button className="btn-mint" onClick={onEnter}>Enter live demo →</button>
          <button className="btn-ghost" onClick={onResults}>See results</button>
        </div>
      </section>

      <FloorArt />

      <section className="numbers">
        <div><b>−{idleCut}%</b><span>empty bay time</span></div>
        <div><b>~1 s</b><span>to decide, not 45 min</span></div>
        <div><b>{kept}%</b><span>ready times kept</span></div>
      </section>

      <section className="steps4">
        {STEPS.map(([label, d], i) => (
          <div key={label} className="s4">
            <div className="s4-icon"><Icon d={d} /></div>
            <span>{label}</span>
            {i < STEPS.length - 1 && <i className="s4-arrow">→</i>}
          </div>
        ))}
      </section>

      <div className="home-foot">Team Kaizen · Tekion Tek-Qubit 2026 · synthetic demo data</div>
    </div>
  );
}
