import { CONFIG, PUBS, GEOS, DEVS, GEO_M, DEV_M, auth, state } from '../config.js';
import { api, load, setChip, esc, fmtMoney, fmtPct, clamp, seededRand } from '../api.js';
import { resolveClient } from '../charts.js';

export async function renderAdmin(root) {
  document.getElementById('page-title').textContent = 'Run auctions';
  document.getElementById('page-sub').textContent = 'Conduct live lots and run simulated auction batches while watching the ML floor-price model outcome.';

  const estCurve = (pub, geo, dev, hr, fl) => {
    const pubIdx = Math.max(1, parseInt(pub.slice(1), 10) || 1);
    const mult = GEO_M[geo] * DEV_M[dev] * (hr >= 18 && hr <= 22 ? 1.25 : 1.0) * (0.8 + 0.05 * (pubIdx - 1));
    const pFill = clamp(1 / (1 + Math.exp((fl - 1.15 * mult) / (0.35 * mult))), 0.01, 0.99);
    const expPrice = Math.max(fl, 0.9 * mult);
    return {pFill, expRev: pFill * expPrice};
  };

  root.innerHTML = `
    <div class="section" style="padding-top:12px">
      <h2 class="section-h">Live lot controls (Admin)</h2>
      <div id="adm-lots"></div>
    </div>
    <div class="admin-grid">
      <div>
        <form id="adm-form" class="toolbar" style="padding-top:0">
          <div class="field"><label for="adm-pub">Publisher</label><select id="adm-pub">${PUBS.map(([id, n]) => `<option value="${id}" ${id === 'p3' ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></div>
          <div class="field"><label for="adm-geo">Country</label><select id="adm-geo">${GEOS.map(g => `<option value="${g}">${g}</option>`).join('')}</select></div>
          <div class="field"><label for="adm-dev">Device</label><select id="adm-dev">${DEVS.map(d => `<option value="${d}" ${d === 'mobile_app' ? 'selected' : ''}>${d}</option>`).join('')}</select></div>
          <div class="field"><label for="adm-hr">Hour</label><input id="adm-hr" type="number" min="0" max="23" value="20" style="width:70px"></div>
          <div class="field"><label for="adm-fl">Floor ($)</label><input id="adm-fl" type="number" min="0" step="0.05" value="1.00" style="width:82px"></div>
          <div class="field"><label for="adm-n">Auctions</label><input id="adm-n" type="number" min="1" max="500" value="60" style="width:78px"></div>
          <button id="adm-run" class="btn" type="submit">Run</button>
          <button id="adm-use-rec" class="btn sec" type="button">Use recommended floor</button>
        </form>
        <div id="adm-log" style="margin-top:14px">
          <p class="muted">Press <b>Run</b> to send auctions and compare live outcomes against the model.</p>
        </div>
      </div>
      <aside class="model-box" aria-live="polite" id="model-box"></aside>
    </div>`;

  let rec = {floor: 1.45, source: 'sample', p_fill: null, expected_revenue: null};
  let stats = {sent: 0, filled: 0, rev: 0, rows: []};
  let running = false;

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
      ? 'Your floor matches the model recommendation.'
      : `Switching to ${fmtMoney(rec.floor)} is estimated at ${diffPct >= 0 ? '+' : ''}${diffPct.toFixed(1)}% expected revenue per auction.`;

    let liveHtml = '<div class="muted">No auctions run yet in this batch.</div>';
    if (stats.sent > 0) {
      const obsFill = stats.filled / stats.sent;
      const obsRev = stats.rev / stats.sent;
      const gap = obsRev - admEst.expRev;
      let gapNote = '';
      if (stats.sent < 20) gapNote = `Too few auctions (${stats.sent}) to judge variance yet.`;
      else if (Math.abs(gap) <= Math.max(0.15, admEst.expRev * 0.25)) gapNote = 'Within normal sampling variation for this batch size.';
      else gapNote = 'Larger than usual gap from expected revenue — worth checking bidder timeouts or floor.';
      liveHtml = `
        <div class="mb-row"><span>Auctions sent</span><b>${stats.sent}</b></div>
        <div class="mb-row"><span>Observed fill rate</span><b>${fmtPct(obsFill)} <span class="muted">(exp ${fmtPct(admEst.pFill)})</span></b></div>
        <div class="mb-row"><span>Observed rev / auction</span><b>${fmtMoney(obsRev)} <span class="muted">(exp ${fmtMoney(admEst.expRev)})</span></b></div>
        <div class="muted" style="margin-top:6px">${esc(gapNote)}</div>`;
    }

    document.getElementById('model-box').innerHTML = `
      <h2>Model outcome</h2>
      <div class="muted">${hasModelNums ? 'Loaded from /recommend-floor model table' : 'Estimated locally from simulator multipliers'} (${esc(rec.source || 'default')}).</div>
      <div class="mb-sec">
        <div class="mb-title">Model recommendation</div>
        <div class="mb-row"><span>Recommended floor</span><b>${fmtMoney(rec.floor)}</b></div>
        <div class="mb-row"><span>Expected fill rate</span><b>${fmtPct(recFill)}</b></div>
        <div class="mb-row"><span>Expected rev / auction</span><b>${fmtMoney(recRev)}</b></div>
      </div>
      <div class="mb-sec">
        <div class="mb-title">Your floor (${fmtMoney(adminFloor)})</div>
        <div class="mb-row"><span>Expected fill rate</span><b>${fmtPct(admEst.pFill)}</b></div>
        <div class="mb-row"><span>Expected rev / auction</span><b>${fmtMoney(admEst.expRev)}</b></div>
        <div class="muted" style="margin-top:6px">${esc(diffNote)}</div>
      </div>
      <div class="mb-sec">
        <div class="mb-title">Live result so far</div>
        ${liveHtml}
      </div>
      <div class="mb-sec muted">Simulated batch runner has no server-side role guard; live lot controls above require an admin JWT.</div>`;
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

  const renderLog = () => {
    document.getElementById('adm-log').innerHTML = `
      <table>
        <thead><tr><th>#</th><th>Winner</th><th class="num">Price</th><th class="num">Latency</th></tr></thead>
        <tbody>
          ${stats.rows.slice(-12).reverse().map(r => `<tr><td>${r.idx}</td><td>${r.filled ? 'Bidder ' + esc(r.winner) : '<span class="muted">Unfilled</span>'}</td><td class="num">${r.filled ? fmtMoney(r.price) : '—'}</td><td class="num">${Math.round(r.lat)} ms</td></tr>`).join('')}
        </tbody>
      </table>`;
  };

  ['adm-pub','adm-geo','adm-dev','adm-hr'].forEach(id => document.getElementById(id).onchange = refreshRec);
  document.getElementById('adm-fl').oninput = renderBox;
  document.getElementById('adm-use-rec').onclick = () => {
    document.getElementById('adm-fl').value = (+rec.floor).toFixed(2);
    renderBox();
  };

  document.getElementById('adm-form').onsubmit = async e => {
    e.preventDefault();
    if (running) return;
    running = true;
    const btn = document.getElementById('adm-run');
    btn.disabled = true;
    const n = clamp(parseInt(document.getElementById('adm-n').value || '60', 10), 1, 500);
    const pub = document.getElementById('adm-pub').value;
    const geo = document.getElementById('adm-geo').value;
    const dev = document.getElementById('adm-dev').value;
    const hr = clamp(parseInt(document.getElementById('adm-hr').value || '20', 10), 0, 23);
    const floor = +document.getElementById('adm-fl').value || 0;

    stats = {sent: 0, filled: 0, rev: 0, rows: []};
    const r = seededRand(Date.now());
    for (let i = 1; i <= n; i++) {
      const body = {
        request_id: (crypto.randomUUID ? crypto.randomUUID() : '00000000-0000-4000-8000-' + String(Date.now() + i).slice(-12).padStart(12, '0')),
        publisher_id: pub, geo, device: dev, hour: hr, floor
      };
      const resp = await load('/bid', () => {
        const pubIdx = Math.max(1, parseInt(pub.slice(1), 10) || 1);
        const m = GEO_M[geo] * DEV_M[dev] * (hr >= 18 && hr <= 22 ? 1.25 : 1.0) * (0.8 + 0.05 * (pubIdx - 1));
        const bids = [
          {name:'A', bid: r() < 0.1 ? null : +(1.0 * m * (0.7 + r() * 0.7)).toFixed(4), timed_out: r() < 0.03},
          {name:'B', bid: r() < 0.2 ? null : +(0.9 * m * (0.7 + r() * 0.7)).toFixed(4), timed_out: r() < 0.03},
          {name:'C', bid: r() < 0.15 ? null : +(1.1 * m * (0.7 + r() * 0.7)).toFixed(4), timed_out: r() < 0.03},
          {name:'D', bid: r() < 0.3 ? null : +(0.8 * m * (0.7 + r() * 0.7)).toFixed(4), timed_out: r() < 0.03}
        ];
        const rc = resolveClient(bids, floor);
        return {filled: rc.winner !== null, winner: rc.winner, price: rc.price, latency_ms: 22 + r() * 18};
      }, {method: 'POST', body: JSON.stringify(body)});
      setChip();
      stats.sent += 1;
      if (resp.filled) { stats.filled += 1; stats.rev += +resp.price || 0; }
      stats.rows.push({idx: i, filled: resp.filled, winner: resp.winner, price: resp.price, lat: resp.latency_ms});
      if (i % 5 === 0 || i === n) { renderBox(); renderLog(); }
    }
    btn.disabled = false;
    running = false;
  };

  const renderAdminLots = async () => {
    const host = document.getElementById('adm-lots');
    if (!auth.user || auth.user.role !== 'admin') {
      host.innerHTML = `<p class="muted">Sign in as an <b>admin</b> on the <a href="#login">Account</a> page to create, start, pause, extend, or close live lots.</p>`;
      return;
    }
    let lots = [];
    try { lots = await api('/api/v1/lots'); } catch (e) { host.innerHTML = `<p class="err-msg">${esc(e.message)}</p>`; return; }
    host.innerHTML = `
      <form id="new-lot-form" class="toolbar" style="padding-top:0">
        <div class="field"><label for="nl-title">New lot title</label><input id="nl-title" type="text" placeholder="e.g. US CTV Slot" style="width:190px" required></div>
        <div class="field"><label for="nl-floor">Floor ($)</label><input id="nl-floor" type="number" step="0.5" min="0" value="10.00" style="width:82px"></div>
        <div class="field"><label for="nl-inc">Min inc ($)</label><input id="nl-inc" type="number" step="0.25" min="0.25" value="1.00" style="width:82px"></div>
        <div class="field"><label for="nl-dur">Duration (s)</label><input id="nl-dur" type="number" min="10" max="3600" value="120" style="width:82px"></div>
        <button class="btn sec" type="submit">Create lot</button>
      </form>
      <table>
        <thead><tr><th>Lot</th><th>Status</th><th class="num">High bid</th><th>Leader</th><th>Controls</th></tr></thead>
        <tbody>
          ${lots.map(l => `<tr>
            <td><b>${esc(l.title)}</b></td>
            <td><span class="lot-pill ${esc(l.status)}">${esc(l.status)}</span></td>
            <td class="num">${l.high_bid_cents !== null ? fmtMoney(l.high_bid_cents / 100) : fmtMoney(l.floor_cents / 100) + ' (floor)'}</td>
            <td>${esc(l.high_bidder_name || '—')}</td>
            <td>
              <button class="btn sec" data-act="start" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Start</button>
              <button class="btn sec" data-act="pause" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Pause</button>
              <button class="btn sec" data-act="extend" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">+30s</button>
              <button class="btn sec" data-act="close" data-id="${esc(l.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Close</button>
            </td>
          </tr>`).join('') || '<tr><td colspan="5" class="muted">No lots yet.</td></tr>'}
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
    document.getElementById('new-lot-form').onsubmit = async ev => {
      ev.preventDefault();
      try {
        await api('/api/v1/lots', {method: 'POST', body: JSON.stringify({
          title: document.getElementById('nl-title').value,
          floor_cents: Math.round((+document.getElementById('nl-floor').value || 0) * 100),
          min_inc_cents: Math.round((+document.getElementById('nl-inc').value || 1) * 100),
          duration_s: parseInt(document.getElementById('nl-dur').value || '120', 10)
        })});
        renderAdminLots();
      } catch (err) { document.getElementById('adm-lot-err').textContent = err.message; }
    };
    host.querySelectorAll('button[data-act]').forEach(b => {
      b.onclick = async () => {
        try {
          await api(`/api/v1/lots/${b.dataset.id}/${b.dataset.act}`, {method: 'POST'});
          renderAdminLots();
        } catch (err) { document.getElementById('adm-lot-err').textContent = err.message; }
      };
    });
  };

  await renderAdminLots();
  await refreshRec();
}
