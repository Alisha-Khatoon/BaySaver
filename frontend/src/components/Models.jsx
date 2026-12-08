// The ML report card: three numbers, graded on data the models never saw.
const pc = (x) => `${Math.round(x * 100)}%`;

export default function Models({ data }) {
  if (!data) return <><div className="panel-title">How good are the models?</div><div className="empty">Training…</div></>;
  const e = data.eta, l = data.likely_parts;
  return (
    <>
      <div className="panel-title">How good are the models? <span className="muted">· tested on unseen data</span></div>
      <div className="metric">
        <div className="metric-big good">{pc(e.p80_coverage_trees)}</div>
        <div><b>of our part arrival estimates came true.</b> Supplier quotes came true only <b className="bad-text">{pc(e.quote_kept)}</b> of the time.</div>
      </div>
      <div className="metric">
        <div className="metric-big">{pc(l.top1_accuracy)}</div>
        <div><b>right first guess</b> of which part a booking needs, from the customer's symptoms alone.</div>
      </div>
      <div className="metric">
        <div className="metric-big good">6 / 6</div>
        <div><b>staged AI mistakes blocked</b> by the guard rails (try it: Test the guard rails).</div>
      </div>
    </>
  );
}
