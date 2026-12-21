import { esc, fmtMoney, clamp } from './api.js';

export function lineChart(host, pts, opts = {}) {
  const W = 600, H = 170, P = {l: 46, r: 16, t: 14, b: 24};
  const n = pts.length;
  const fmt = opts.fmt || (v => v.toFixed(1));
  const color = opts.color || 'var(--accent)';
  const vals = pts.map(p => p.y);
  let lo = opts.min !== undefined ? opts.min : Math.min(...vals, 0);
  let hi = opts.max !== undefined ? opts.max : Math.max(...vals, 1);
  if (hi <= lo) hi = lo + 1;
  const X = i => n < 2 ? (P.l + W - P.r) / 2 : P.l + (W - P.l - P.r) * i / (n - 1);
  const Y = v => P.t + (H - P.t - P.b) * (1 - (v - lo) / (hi - lo));

  const ticks = [lo, lo + (hi - lo) / 3, lo + 2 * (hi - lo) / 3, hi];
  const grid = ticks.map(t => {
    const y = Y(t).toFixed(1);
    return `<line x1="${P.l}" y1="${y}" x2="${W - P.r}" y2="${y}" stroke="var(--line)" stroke-width="1"/>
            <text x="${P.l - 6}" y="${+y + 4}" text-anchor="end" font-size="10.5" fill="var(--muted)">${esc(fmt(t))}</text>`;
  }).join('');

  const xLabels = n >= 2
    ? [0, Math.floor((n - 1) / 2), n - 1].map(i =>
        `<text x="${X(i).toFixed(1)}" y="${H - 5}" text-anchor="${i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}" font-size="10.5" fill="var(--muted)">${esc(pts[i].x)}</text>`
      ).join('')
    : (n === 1 ? `<text x="${X(0).toFixed(1)}" y="${H - 5}" text-anchor="middle" font-size="10.5" fill="var(--muted)">${esc(pts[0].x)}</text>` : '');

  const d = n >= 2
    ? pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${X(i).toFixed(1)},${Y(p.y).toFixed(1)}`).join(' ')
    : (n === 1 ? `M${P.l},${Y(pts[0].y).toFixed(1)} L${W - P.r},${Y(pts[0].y).toFixed(1)}` : '');

  const flags = (opts.flags || []).map(i =>
    (i >= 0 && i < n) ? `<circle cx="${X(i).toFixed(1)}" cy="${Y(pts[i].y).toFixed(1)}" r="3.5" fill="var(--bad)"/>` : ''
  ).join('');

  const marks = (opts.marks || []).map(m => {
    const x = X(m.i).toFixed(1);
    const dash = m.dash ? 'stroke-dasharray="4 3"' : '';
    return `<line x1="${x}" y1="${P.t}" x2="${x}" y2="${H - P.b}" stroke="${m.color || 'var(--muted)'}" stroke-width="1.5" ${dash}/>
            <text x="${+x + 4}" y="${P.t + 11}" font-size="10.5" font-weight="600" fill="${m.color || 'var(--muted)'}">${esc(m.label)}</text>`;
  }).join('');

  host.innerHTML = `<div class="svg-wrap">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.ariaLabel || 'Line chart')}">
      ${grid}${xLabels}${marks}
      <path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      ${flags}
      <line class="h-line" x1="0" y1="${P.t}" x2="0" y2="${H - P.b}" stroke="var(--muted)" stroke-width="1" stroke-dasharray="2 2" visibility="hidden"/>
      <circle class="h-dot" cx="0" cy="0" r="3.5" fill="${color}" visibility="hidden"/>
    </svg>
    <div class="tooltip"></div>
  </div>`;

  if (n === 0) return;
  const svg = host.querySelector('svg');
  const hLine = host.querySelector('.h-line');
  const hDot = host.querySelector('.h-dot');
  const tip = host.querySelector('.tooltip');
  svg.addEventListener('mousemove', ev => {
    const rect = svg.getBoundingClientRect();
    const x = (ev.clientX - rect.left) * (W / rect.width);
    const i = n < 2 ? 0 : clamp(Math.round((x - P.l) / (W - P.l - P.r) * (n - 1)), 0, n - 1);
    const cx = X(i), cy = Y(pts[i].y);
    hLine.setAttribute('x1', cx); hLine.setAttribute('x2', cx); hLine.setAttribute('visibility', 'visible');
    hDot.setAttribute('cx', cx); hDot.setAttribute('cy', cy); hDot.setAttribute('visibility', 'visible');
    tip.textContent = `${pts[i].x}: ${fmt(pts[i].y)}`;
    tip.style.display = 'block';
    tip.style.left = Math.min(rect.width - 110, Math.max(4, (cx / W) * rect.width + 8)) + 'px';
    tip.style.top = '6px';
  });
  svg.addEventListener('mouseleave', () => {
    hLine.setAttribute('visibility', 'hidden');
    hDot.setAttribute('visibility', 'hidden');
    tip.style.display = 'none';
  });
}

export function resolveClient(bidders, floor) {
  const valid = bidders.filter(b => !b.timed_out && b.bid !== null && b.bid >= floor)
    .sort((a, b) => (b.bid - a.bid) || a.name.localeCompare(b.name));
  if (!valid.length) return {winner: null, price: null, reason: 'No valid bids at or above floor.'};
  if (valid.length === 1) return {winner: valid[0].name, price: +floor.toFixed(4), reason: `Single valid bid; winner pays the floor (${fmtMoney(floor)}).`};
  const second = valid[1].bid;
  const base = Math.max(second, floor);
  const price = +Math.min(valid[0].bid, base + 0.01).toFixed(4);
  return {winner: valid[0].name, price, reason: `Second-highest valid bid is ${fmtMoney(second)}. Winner pays max(second, floor) + $0.01, capped at own bid (${fmtMoney(price)}).`};
}
