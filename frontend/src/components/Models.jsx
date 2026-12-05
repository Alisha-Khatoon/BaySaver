// The ML report card: graded on data the models never saw.
const pc = (x) => `${Math.round(x * 100)}%`;

export default function Models({ data }) {
  if (!data) return <><div className="panel-title">Model report card</div><div className="empty">Training…</div></>;
  const e = data.eta, l = data.likely_parts;
  return (
    <>
      <div className="panel-title">Model report card <span className="muted">· held-out data</span></div>
      <div className="metric">
        <div className="metric-big bad">{pc(e.quote_kept)}</div>
        <div>of supplier quotes were kept on time</div>
      </div>
      <div className="metric">
        <div className="metric-big good">{pc(e.p80_coverage_trees)}</div>
        <div>of our honest P80 ETAs held (target 80%) · {e.method}, beat lookup baseline
          ({e.trees_pinball} vs {e.lookup_pinball} quantile loss)</div>
      </div>
      <div className="metric">
        <div className="metric-big">{pc(l.top1_accuracy)}</div>
        <div>top-1 accuracy for likely parts from symptoms · average error vs true odds {pc(l.mean_abs_error_vs_truth)}
          {l.uses_make ? "" : " · car make dropped (no gain)"}</div>
      </div>
    </>
  );
}
