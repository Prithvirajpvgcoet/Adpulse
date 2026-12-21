import { CONFIG } from '../config.js';
import { load, esc, fmtMoney, fmtPct, fmtInt, demoTimeseries, demoBreakdown, demoAlerts } from '../api.js';
import { lineChart } from '../charts.js';

export async function renderOverview(root) {
  document.getElementById('page-title').textContent = 'Overview';
  document.getElementById('page-sub').textContent = 'How the last hour went: revenue, how many auctions were filled, and anything that changed sharply.';
  const [tsRaw, bdRaw, alRaw] = await Promise.all([
    load(CONFIG.paths.timeseries, demoTimeseries),
    load(CONFIG.paths.breakdown, demoBreakdown),
    load(CONFIG.paths.alerts, demoAlerts)
  ]);
  const ts = Array.isArray(tsRaw) ? tsRaw : [];
  const bd = Array.isArray(bdRaw) ? bdRaw : [];
  const al = Array.isArray(alRaw) ? alRaw : [];

  let rev = 0, reqs = 0, filled = 0;
  for (const r of ts) { rev += +r.rev || 0; reqs += +r.req || 0; filled += (+r.req || 0) * (+r.fill || 0); }
  const fillRate = reqs > 0 ? filled / reqs : 0;
  const avgPrice = filled > 0 ? rev / filled : 0;
  const last10 = ts.slice(-10);
  const p99 = last10.length ? Math.max(...last10.map(r => +r.p99 || 0)) : 0;

  const mid = Math.floor(ts.length / 2);
  const h1 = ts.slice(0, mid), h2 = ts.slice(mid);
  const sum = (arr, fn) => arr.reduce((a, b) => a + fn(b), 0);
  const rev1 = sum(h1, r => +r.rev || 0), rev2 = sum(h2, r => +r.rev || 0);
  const req1 = sum(h1, r => +r.req || 0), req2 = sum(h2, r => +r.req || 0);
  const fil1 = req1 > 0 ? sum(h1, r => (+r.req || 0) * (+r.fill || 0)) / req1 : 0;
  const fil2 = req2 > 0 ? sum(h2, r => (+r.req || 0) * (+r.fill || 0)) / req2 : 0;
  const revD = rev1 > 0 ? ((rev2 - rev1) / rev1) * 100 : 0;
  const reqD = req1 > 0 ? ((req2 - req1) / req1) * 100 : 0;
  const filD = (fil2 - fil1) * 100;

  const drops = [];
  const flagIdx = [];
  for (let i = 1; i < ts.length; i++) {
    const prev = ts.slice(Math.max(0, i - 5), i);
    const avgPrev = prev.reduce((a, b) => a + (+b.fill || 0), 0) / prev.length;
    const deltaPts = ((+ts[i].fill || 0) - avgPrev) * 100;
    if (deltaPts <= -10) {
      flagIdx.push(i);
      drops.push({t: ts[i].t, msg: `Fill rate fell from ${(avgPrev * 100).toFixed(0)}% to ${((+ts[i].fill || 0) * 100).toFixed(0)}% (${deltaPts.toFixed(0)} points).`});
    }
  }
  const worstBidder = al.slice().sort((a, b) => (+b.timeout_rate || 0) - (+a.timeout_rate || 0))[0];

  const pubMap = new Map();
  for (const r of bd) {
    const k = r.publisher_id;
    const o = pubMap.get(k) || {publisher: r.publisher || k, auctions: 0, filled: 0, revenue: 0};
    o.auctions += +r.auctions || 0;
    o.filled += +r.filled || 0;
    o.revenue += +r.revenue || 0;
    pubMap.set(k, o);
  }
  const topPubs = Array.from(pubMap.values()).sort((a, b) => b.revenue - a.revenue).slice(0, 5);

  const deltaHtml = (v, unit) => {
    if (!ts.length) return '<div class="delta">—</div>';
    const cls = v > 0.05 ? 'up' : v < -0.05 ? 'down' : '';
    const sign = v > 0 ? '+' : '';
    return `<div class="delta ${cls}">${sign}${v.toFixed(1)}${unit} vs earlier half</div>`;
  };

  root.innerHTML = `
    <div class="figures">
      <div class="figure"><div class="lbl">Revenue</div><b>${fmtMoney(rev)}</b>${deltaHtml(revD, '%')}</div>
      <div class="figure"><div class="lbl">Auctions</div><b>${fmtInt(reqs)}</b>${deltaHtml(reqD, '%')}</div>
      <div class="figure"><div class="lbl">Fill rate</div><b>${fmtPct(fillRate)}</b>${deltaHtml(filD, ' pts')}</div>
      <div class="figure"><div class="lbl">Avg price</div><b>${fmtMoney(avgPrice)}</b><div class="delta">Revenue / filled</div></div>
      <div class="figure"><div class="lbl">p99 latency</div><b>${Math.round(p99)} ms</b><div class="delta">Peak of last 10 min</div></div>
    </div>
    <div class="charts-2">
      <div class="chart-box"><h2>Fill rate per minute (%)</h2><div id="ch-fill"></div></div>
      <div class="chart-box"><h2>Revenue per minute</h2><div id="ch-rev"></div></div>
    </div>
    <div class="section">
      <h2 class="section-h">Worth a look</h2>
      ${drops.slice(-2).map(d => `<div class="note-row"><div class="note-t">${esc(d.t)}</div><div>${esc(d.msg)}</div></div>`).join('') || '<div class="note-row"><div class="note-t">now</div><div>No fill-rate drops of 10 points or more in this window.</div></div>'}
      ${worstBidder ? `<div class="note-row"><div class="note-t">now</div><div>Bidder ${esc(worstBidder.bidder)} timed out on ${fmtPct(worstBidder.timeout_rate)} of calls, the most of any bidder.</div></div>` : ''}
    </div>
    <div class="section">
      <h2 class="section-h">Top publishers</h2>
      <table>
        <thead><tr><th>Publisher</th><th class="num">Auctions</th><th class="num">Fill rate</th><th class="num">Revenue</th></tr></thead>
        <tbody>
          ${topPubs.map(p => `<tr><td>${esc(p.publisher)}</td><td class="num">${fmtInt(p.auctions)}</td><td class="num">${fmtPct(p.auctions ? p.filled / p.auctions : 0)}</td><td class="num">${fmtMoney(p.revenue)}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">No rows yet.</td></tr>'}
        </tbody>
      </table>
    </div>`;

  const fillPts = ts.map(r => ({x: r.t, y: (+r.fill || 0) * 100}));
  const revPts = ts.map(r => ({x: r.t, y: +r.rev || 0}));
  const fVals = fillPts.map(p => p.y);
  const fMin = fVals.length ? Math.max(0, Math.floor(Math.min(...fVals) - 4)) : 0;
  const fMax = fVals.length ? Math.min(100, Math.ceil(Math.max(...fVals) + 4)) : 100;
  lineChart(document.getElementById('ch-fill'), fillPts, {min: fMin, max: fMax, fmt: v => v.toFixed(0) + '%', flags: flagIdx, ariaLabel: 'Fill rate per minute'});
  lineChart(document.getElementById('ch-rev'), revPts, {min: 0, fmt: v => '$' + Math.round(v), ariaLabel: 'Revenue per minute'});
}
