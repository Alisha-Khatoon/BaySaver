// Colour roles for text: times blue, money bold, part numbers as amber chips, RO numbers grey.
// highlight("Ready 11:00 AM, $39, part BP-220") -> the same text with those pieces styled.
const RE = /(\b\d{1,2}:\d{2}\s?[AP]M\b(?:\s\(\+\d+d\))?)|(\$\d[\d,]*)|(\b[A-Z]{2}-\d{3}[A-Z]?\b)|(\bRO-\d+\b)/g;

export function highlight(text = "") {
  const out = [];
  let last = 0, m, i = 0;
  RE.lastIndex = 0;
  while ((m = RE.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const cls = m[1] ? "hl-time" : m[2] ? "hl-money" : m[3] ? "hl-part" : "hl-ro";
    out.push(<span key={i++} className={cls}>{m[0]}</span>);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}
