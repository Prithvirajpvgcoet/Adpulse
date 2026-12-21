import { CONFIG, PUBS, GEOS, DEVS, GEO_M, DEV_M, state } from '../config.js';
import { load, setChip, esc, fmtMoney, clamp } from '../api.js';
import { lineChart } from '../charts.js';

export async function renderFloors(root) {
  document.getElementById('page-title').textContent = 'Floors';
  document.getElementById('page-sub').textContent = 'The floor is the lowest price a publisher will accept. Too low leaves money on the table; too high leaves auctions unsold.';
  root.innerHTML = `
    <div class="toolbar">
      <div class="field"><label for="fl-pub">Publisher</label><select id="fl-pub">${PUBS.map(([id, n]) => `<option value="${id}" ${id === 'p3' ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></div>
      <div class="field"><label for="fl-geo">Country</label><select id="fl-geo">${GEOS.map(g => `<option value="${g}">${g}</option>`).join('')}</select></div>
      <div class="field"><label for="fl-dev">Device</label><select id="fl-dev">${DEVS.map(d => `<option value="${d}" ${d === 'mobile_app' ? 'selected' : ''}>${d}</option>`).join('')}</select></div>
      <div class="field"><label for="fl-hr">Hour</label><input id="fl-hr" type="number" min="0" max="23" value="20" style="width:74px"></div>
    </div>
    <div class="floors-wrap">
      <div id="ch-floor"></div>
      <div id="fl-sum" class="sum"></div>
    </div>`;

  const update = async () => {
    const pub = document.getElementById('fl-pub').value;
    const geo = document.getElementById('fl-geo').value;
    const dev = document.getElementById('fl-dev').value;
    const hr = clamp(parseInt(document.getElementById('fl-hr').value || '20', 10), 0, 23);
    state.usingDemo = false;
    const q = `?publisher_id=${encodeURIComponent(pub)}&geo=${encodeURIComponent(geo)}&device=${encodeURIComponent(dev)}&hour=${hr}`;
    const rec = await load(CONFIG.paths.floor + q, () => ({floor: 1.45, source: 'sample'}));
    setChip();

    const pubIdx = Math.max(1, parseInt(pub.slice(1), 10) || 1);
    const mult = GEO_M[geo] * DEV_M[dev] * (hr >= 18 && hr <= 22 ? 1.25 : 1.0) * (0.8 + 0.05 * (pubIdx - 1));
    const pts = [];
    for (let f = 0.10; f <= 3.001; f += 0.05) {
      const fl = +f.toFixed(2);
      const pFill = 1 / (1 + Math.exp((fl - 1.15 * mult) / (0.35 * mult)));
      const expPrice = Math.max(fl, 0.9 * mult);
      pts.push({x: '$' + fl.toFixed(2), y: +(pFill * expPrice).toFixed(3), f: fl});
    }
    const idx100 = pts.findIndex(p => Math.abs(p.f - 1.0) < 0.03);
    let idxRec = pts.findIndex(p => p.f >= (+rec.floor || 1.0) - 0.025);
    if (idxRec < 0) idxRec = pts.length - 1;
    lineChart(document.getElementById('ch-floor'), pts, {
      min: 0,
      fmt: v => '$' + v.toFixed(2),
      marks: [
        {i: Math.max(0, idx100), label: '$1.00', color: 'var(--muted)', dash: true},
        {i: idxRec, label: `recommended ${fmtMoney(rec.floor)}`, color: 'var(--accent)', dash: false}
      ],
      ariaLabel: 'Expected revenue per auction by floor'
    });
    const hasModel = rec.p_fill !== null && rec.p_fill !== undefined && rec.expected_revenue !== null && rec.expected_revenue !== undefined;
    document.getElementById('fl-sum').innerHTML = `
      <div><b>Recommended floor: ${fmtMoney(rec.floor)}</b> <span class="muted">(source: ${esc(rec.source || 'model')})</span></div>
      ${hasModel ? `<div class="muted" style="margin-top:4px">Model expected fill rate: <b>${(rec.p_fill * 100).toFixed(1)}%</b> · expected revenue/auction: <b>${fmtMoney(rec.expected_revenue)}</b>.</div>` : ''}
      <div class="muted" style="margin-top:4px">Curve is estimated locally from the simulator's bid multipliers across the 0.10–3.00 training grid.</div>`;
  };
  ['fl-pub','fl-geo','fl-dev','fl-hr'].forEach(id => document.getElementById(id).onchange = update);
  await update();
}
