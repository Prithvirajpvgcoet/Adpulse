import { CONFIG, PUBS, GEOS, DEVS, GEO_M, DEV_M, auth, state } from '../config.js';
import { api, load, setChip, esc, fmtMoney, fmtPct, clamp } from '../api.js';

export async function renderAdmin(root) {
  document.getElementById('page-title').textContent = 'Run auctions';
  document.getElementById('page-sub').textContent = 'Create ML-priced lots, conduct live auctions, and settle winners directly into Overview and Reports.';

  const estCurve = (pub, geo, dev, hr, fl) => {
    const pubIdx = Math.max(1, parseInt(pub.slice(1), 10) || 1);
    const mult = GEO_M[geo] * DEV_M[dev] * (hr >= 18 && hr <= 22 ? 1.25 : 1.0) * (0.8 + 0.05 * (pubIdx - 1));
    const pFill = clamp(1 / (1 + Math.exp((fl - 1.15 * mult) / (0.35 * mult))), 0.01, 0.99);
    const expPrice = Math.max(fl, 0.9 * mult);
    return {pFill, expRev: pFill * expPrice};
  };

  root.innerHTML = `
    <div class="admin-grid">
      <div>
        <h2 class="section-h">Create ML-priced live lot</h2>
        <form id="new-lot-form" class="toolbar" style="padding-top:4px">
          <div class="field"><label for="nl-title">Lot title</label><input id="nl-title" type="text" placeholder="e.g. US CTV Prime Slot" style="width:185px" required></div>
          <div class="field"><label for="adm-pub">Publisher</label><select id="adm-pub">${PUBS.map(([id, n]) => `<option value="${id}" ${id === 'p8' ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></div>
          <div class="field"><label for="adm-geo">Country</label><select id="adm-geo">${GEOS.map(g => `<option value="${g}">${g}</option>`).join('')}</select></div>
          <div class="field"><label for="adm-dev">Device</label><select id="adm-dev">${DEVS.map(d => `<option value="${d}">${d}</option>`).join('')}</select></div>
          <div class="field"><label for="adm-hr">Hour</label><input id="adm-hr" type="number" min="0" max="23" value="20" style="width:68px"></div>
          <div class="field"><label for="adm-fl">Reserve floor ($)</label><input id="adm-fl" type="number" step="0.01" min="0" value="1.00" style="width:92px"></div>
          <div class="field"><label for="nl-inc">Min inc ($)</label><input id="nl-inc" type="number" step="0.01" min="0.01" value="0.50" style="width:80px"></div>
          <div class="field"><label for="nl-dur">Duration (s)</label><input id="nl-dur" type="number" min="10" max="3600" value="120" style="width:80px"></div>
          <button class="btn" type="submit">Create lot</button>
          <button id="adm-use-rec" class="btn sec" type="button">Use recommended floor</button>
        </form>
        <div id="adm-lots" style="margin-top:16px"></div>
      </div>
      <aside class="model-box" aria-live="polite" id="model-box"></aside>
    </div>`;

  let rec = {floor: 1.45, source: 'sample', p_fill: null, expected_revenue: null};
  let lots = [];

  const renderBox = () => {
    const pub = document.getElementById('adm-pub').value;
    const geo = document.getElementById('adm-geo').value;
    const dev = document.getElementById('adm-dev').value;
    const hr = clamp(parseInt(document.getElementById('adm-hr').value || '20', 10), 0, 23);
    const adminFloor = +document.getElementById('adm-fl').value || 0;

    const recEst = estCurve(pub, geo, dev, hr, rec.floor);
    const hasModelNums = rec.p_fill !== null && rec.p_fill !== undefined && rec.expected_revenue !== null && rec.expected_revenue !== undefined;
    const recFill = hasModelNums ? +rec.p_fill : recEst.pFill;
    const recRev = hasModelNums ? +rec.expected_revenue : recEst.expRev;

    const admEst = estCurve(pub, geo, dev, hr, adminFloor);
    const diffPct = admEst.expRev > 0 ? ((recRev - admEst.expRev) / admEst.expRev) * 100 : 0;
    const diffNote = Math.abs(adminFloor - rec.floor) < 0.03
      ? 'Reserve floor matches the ML model recommendation.'
      : `Switching to ${fmtMoney(rec.floor)} is estimated at ${diffPct >= 0 ? '+' : ''}${diffPct.toFixed(1)}% expected revenue per auction.`;

    const closedLots = lots.filter(l => l.status === 'closed');
    let liveHtml = '<div class="muted">No closed live lots yet. Close a lot to settle it into analytics.</div>';
    if (closedLots.length) {
      const filledCnt = closedLots.filter(l => l.high_bid_cents !== null).length;
      const totRev = closedLots.reduce((a, l) => a + (l.high_bid_cents ? l.high_bid_cents / 100 : 0), 0);
      liveHtml = `
        <div class="mb-row"><span>Settled live lots</span><b>${closedLots.length}</b></div>
        <div class="mb-row"><span>Observed fill rate</span><b>${fmtPct(filledCnt / closedLots.length)}</b></div>
        <div class="mb-row"><span>Observed rev / lot</span><b>${fmtMoney(totRev / closedLots.length)}</b></div>`;
    }

    document.getElementById('model-box').innerHTML = `
      <h2>Model outcome</h2>
      <div class="muted">${hasModelNums ? 'Loaded from /recommend-floor model table' : 'Estimated locally from simulator multipliers'} (${esc(rec.source || 'default')}).</div>
      <div class="mb-sec">
        <div class="mb-title">Model recommendation (${esc(pub)} / ${esc(geo)} / ${esc(dev)})</div>
        <div class="mb-row"><span>Recommended floor</span><b>${fmtMoney(rec.floor)}</b></div>
        <div class="mb-row"><span>Expected fill rate</span><b>${fmtPct(recFill)}</b></div>
        <div class="mb-row"><span>Expected rev / auction</span><b>${fmtMoney(recRev)}</b></div>
      </div>
      <div class="mb-sec">
        <div class="mb-title">Selected reserve (${fmtMoney(adminFloor)})</div>
        <div class="mb-row"><span>Expected fill rate</span><b>${fmtPct(admEst.pFill)}</b></div>
        <div class="mb-row"><span>Expected rev / auction</span><b>${fmtMoney(admEst.expRev)}</b></div>
        <div class="muted" style="margin-top:6px">${esc(diffNote)}</div>
      </div>
      <div class="mb-sec">
        <div class="mb-title">Settled live auctions</div>
        ${liveHtml}
      </div>
      <div class="mb-sec muted">Protected by server-side admin JWT; closing a lot writes directly to auctions &amp; bids.</div>`;
  };

  const refreshRec = async () => {
    const pub = document.getElementById('adm-pub').value;
    const geo = document.getElementById('adm-geo').value;
    const dev = document.getElementById('adm-dev').value;
    const hr = clamp(parseInt(document.getElementById('adm-hr').value || '20', 10), 0, 23);
    state.usingDemo = false;
    const q = `?publisher_id=${encodeURIComponent(pub)}&geo=${encodeURIComponent(geo)}&device=${encodeURIComponent(dev)}&hour=${hr}`;
    rec = await load(CONFIG.paths.floor + q, () => ({floor: 1.45, source: 'sample', p_fill: null, expected_revenue: null}));
    setChip();
    renderBox();
  };

  const renderAdminLots = async () => {
    const host = document.getElementById('adm-lots');
    try { lots = await api('/api/v1/lots'); } catch (e) { host.innerHTML = `<p class="err-msg">${esc(e.message)}</p>`; return; }
    renderBox();
    host.innerHTML = `
      <h2 class="section-h">Live lots</h2>
      <table>
        <thead><tr><th>Lot</th><th>Segment</th><th>Status</th><th class="num">High bid</th><th>Leader</th><th>Controls</th></tr></thead>
        <tbody>
          ${lots.map(l => `<tr>
            <td><b>${esc(l.title)}</b></td>
            <td class="muted">${esc(l.publisher_id)} · ${esc(l.geo)} · ${esc(l.device)}</td>
            <td><span class="lot-pill ${esc(l.status)}">${esc(l.status)}</span></td>
            <td class="num">${l.high_bid_cents !== null ? fmtMoney(l.high_bid_cents / 100) : fmtMoney(l.floor_cents / 100) + ' (floor)'}</td>
            <td>${esc(l.high_bidder_name || '—')}</td>
            <td>
              ${l.status === 'closed'
                ? `<button class="btn sec" data-inspect="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Inspect</button>`
                : `<button class="btn sec" data-act="start" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Start</button>
                   <button class="btn sec" data-act="pause" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Pause</button>
                   <button class="btn sec" data-act="extend" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">+30s</button>
                   <button class="btn sec" data-act="close" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Close</button>`}
            </td>
          </tr>`).join('') || '<tr><td colspan="6" class="muted">No lots yet.</td></tr>'}
        </tbody>
      </table>
      <div id="adm-lot-err" class="err-msg"></div>
      <div id="adm-audit" style="margin-top:14px"></div>`;
    try {
      const logs = await api('/api/v1/audit');
      if (logs.length) {
        document.getElementById('adm-audit').innerHTML = `
          <h3 class="section-h">Recent admin audit log</h3>
          <table>
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Detail</th></tr></thead>
            <tbody>${logs.slice(0, 8).map(a => `<tr><td>${esc(new Date(a.ts).toLocaleTimeString())}</td><td>${esc(a.actor_email)}</td><td>${esc(a.action)}</td><td class="muted">${esc(a.target_id.slice(0, 8))}</td><td class="muted">${esc(a.detail)}</td></tr>`).join('')}</tbody>
          </table>`;
      }
    } catch {}
    host.querySelectorAll('button[data-act]').forEach(b => {
      b.onclick = async () => {
        try {
          await api(`/api/v1/lots/${b.dataset.id}/${b.dataset.act}`, {method: 'POST'});
          renderAdminLots();
        } catch (err) { document.getElementById('adm-lot-err').textContent = err.message; }
      };
    });
    host.querySelectorAll('button[data-inspect]').forEach(b => {
      b.onclick = () => {
        sessionStorage.setItem('adpulse_inspect_rid', b.dataset.inspect);
        location.hash = '#inspector';
      };
    });
  };

  ['adm-pub','adm-geo','adm-dev','adm-hr'].forEach(id => document.getElementById(id).onchange = refreshRec);
  document.getElementById('adm-fl').oninput = renderBox;
  document.getElementById('adm-use-rec').onclick = () => {
    document.getElementById('adm-fl').value = (+rec.floor).toFixed(2);
    renderBox();
  };
  document.getElementById('new-lot-form').onsubmit = async ev => {
    ev.preventDefault();
    try {
      await api('/api/v1/lots', {method: 'POST', body: JSON.stringify({
        title: document.getElementById('nl-title').value,
        publisher_id: document.getElementById('adm-pub').value,
        geo: document.getElementById('adm-geo').value,
        device: document.getElementById('adm-dev').value,
        hour: clamp(parseInt(document.getElementById('adm-hr').value || '20', 10), 0, 23),
        floor_cents: Math.round((+document.getElementById('adm-fl').value || 0) * 100),
        min_inc_cents: Math.round((+document.getElementById('nl-inc').value || 0.5) * 100),
        duration_s: parseInt(document.getElementById('nl-dur').value || '120', 10)
      })});
      document.getElementById('nl-title').value = '';
      renderAdminLots();
    } catch (err) { document.getElementById('adm-lot-err').textContent = err.message; }
  };

  await refreshRec();
  await renderAdminLots();
  state.perfTimer = setInterval(() => { if (!document.hidden) renderAdminLots(); }, 3000);
}
