import { CONFIG, PUBS, GEOS, DEVS, GEO_M, DEV_M, state } from '../config.js';
import { api, load, setChip, esc, fmtMoney, clamp } from '../api.js';
import { resolveClient } from '../charts.js';

export async function renderInspector(root) {
  document.getElementById('page-title').textContent = 'Bid inspector';
  document.getElementById('page-sub').textContent = 'Send one request through the auction and see how each bidder responded, who won and why the price is what it is.';
  root.innerHTML = `
    <form id="ins-lookup" class="toolbar">
      <div class="field" style="flex:1;min-width:220px"><label for="ins-rid">Lookup stored request_id</label><input id="ins-rid" type="text" placeholder="Paste request UUID from auctions table"></div>
      <button class="btn sec" type="submit">Lookup</button>
    </form>
    <form id="ins-form" class="toolbar">
      <div class="field"><label for="ins-pub">Publisher</label><select id="ins-pub">${PUBS.map(([id, n]) => `<option value="${id}">${esc(n)}</option>`).join('')}</select></div>
      <div class="field"><label for="ins-geo">Country</label><select id="ins-geo">${GEOS.map(g => `<option value="${g}">${g}</option>`).join('')}</select></div>
      <div class="field"><label for="ins-dev">Device</label><select id="ins-dev">${DEVS.map(d => `<option value="${d}">${d}</option>`).join('')}</select></div>
      <div class="field"><label for="ins-hr">Hour</label><input id="ins-hr" type="number" min="0" max="23" value="20" style="width:74px"></div>
      <div class="field"><label for="fl">Floor ($)</label><input id="fl" type="number" min="0" step="0.05" value="1.00" style="width:86px"></div>
      <button id="send" class="btn" type="submit">Run auction</button>
    </form>
    <div id="ins-out"></div>
    <div id="ins-recent" class="section"></div>`;

  const drawWaterfall = (resp, floor, extraNote = '') => {
    const hasDebug = Array.isArray(resp.bidders);
    const bidders = hasDebug ? resp.bidders : [];
    const calc = resolveClient(bidders, floor);
    const limitPct = clamp((CONFIG.timeoutMs / 100) * 100, 0, 100);
    const rowsHtml = bidders.map(b => {
      const pct = clamp((b.latency_ms / 100) * 100, 2, limitPct);
      let cls = 'lose', status = '';
      if (b.timed_out) { cls = 'to'; status = 'timed out'; }
      else if (b.bid === null) { status = 'no bid'; }
      else if (b.name === resp.winner) { cls = 'win'; status = `${fmtMoney(b.bid)} · winner`; }
      else if (b.bid < floor) { status = `${fmtMoney(b.bid)} · below floor`; }
      else { status = `${fmtMoney(b.bid)} · outbid`; }
      return `<div class="wf-row">
        <div class="wf-name">${esc(b.name)}</div>
        <div class="wf-track"><div class="wf-bar ${cls}" style="width:${pct.toFixed(1)}%"></div><div class="wf-limit" style="left:${limitPct}%"></div></div>
        <div class="wf-meta">${Math.round(b.latency_ms)} ms · ${esc(status)}</div>
      </div>`;
    }).join('');

    const headline = resp.filled
      ? `<b>Bidder ${esc(resp.winner)} won at ${fmtMoney(resp.price)}</b> · decided in ${Math.round(resp.latency_ms)} ms`
      : `<b>Unfilled</b> · decided in ${Math.round(resp.latency_ms)} ms`;

    document.getElementById('ins-out').innerHTML = `
      <div class="wf">${rowsHtml || '<p class="muted">No per-bidder debug payload returned (enable ?debug=1 on /bid).</p>'}
        <div class="wf-axis"><div></div><div class="wf-ticks"><span>0</span><span>25</span><span style="color:var(--bad)">${CONFIG.timeoutMs} ms limit</span><span>75</span><span>100</span></div><div></div></div>
      </div>
      <div class="sum">
        <div>${headline}</div>
        <div class="muted" style="margin-top:4px">${hasDebug ? esc(calc.reason) : 'Local illustration only.'}</div>
        ${extraNote ? `<div class="muted" style="margin-top:4px">${esc(extraNote)}</div>` : ''}
        ${state.usingDemo ? '<div class="muted" style="margin-top:4px">API not reachable: local illustration of the auction rules.</div>' : ''}
      </div>`;
  };

  const run = async () => {
    const floor = +document.getElementById('fl').value || 0;
    const body = {
      request_id: (crypto.randomUUID ? crypto.randomUUID() : '00000000-0000-4000-8000-' + String(Date.now()).slice(-12).padStart(12, '0')),
      publisher_id: document.getElementById('ins-pub').value,
      geo: document.getElementById('ins-geo').value,
      device: document.getElementById('ins-dev').value,
      hour: clamp(parseInt(document.getElementById('ins-hr').value || '20', 10), 0, 23),
      floor
    };
    state.usingDemo = false;
    const resp = await load(CONFIG.paths.bid, () => {
      const m = GEO_M[body.geo] * DEV_M[body.device] * (body.hour >= 18 && body.hour <= 22 ? 1.25 : 1.0);
      const sim = [
        {name: 'A', bid: +(1.0 * m * 0.95).toFixed(4), latency_ms: 21.4, timed_out: false},
        {name: 'B', bid: +(0.9 * m * 1.02).toFixed(4), latency_ms: 18.7, timed_out: false},
        {name: 'C', bid: +(1.1 * m * 1.12).toFixed(4), latency_ms: 24.9, timed_out: false},
        {name: 'D', bid: null, latency_ms: CONFIG.timeoutMs, timed_out: true}
      ];
      const rc = resolveClient(sim, floor);
      return {filled: rc.winner !== null, winner: rc.winner, price: rc.price, latency_ms: 24.9, bidders: sim};
    }, {method: 'POST', body: JSON.stringify(body)});
    setChip();
    drawWaterfall(resp, floor);
  };

  const loadStored = async rid => {
    try {
      state.usingDemo = false;
      const resp = await api(`/api/v1/requests/${encodeURIComponent(rid)}`);
      setChip();
      drawWaterfall(resp, +resp.floor || 0, `Stored run_tag=${resp.run_tag} · ${resp.publisher_id} · ${resp.geo}/${resp.device} · floor ${fmtMoney(resp.floor)}`);
    } catch (err) {
      document.getElementById('ins-out').innerHTML = `<div class="err-msg">${esc(err.message)}</div>`;
    }
  };

  const loadRecent = async () => {
    const host = document.getElementById('ins-recent');
    try {
      const rows = await api('/api/v1/requests?limit=8');
      if (!rows.length) { host.innerHTML = '<p class="muted">No stored auctions in PostgreSQL yet.</p>'; return; }
      host.innerHTML = `
        <h2 class="section-h">Recent logged auctions</h2>
        <table>
          <thead><tr><th>Run</th><th>Segment</th><th>Winner</th><th class="num">Price</th><th></th></tr></thead>
          <tbody>
            ${rows.map(r => `<tr>
              <td>${esc(r.run_tag)}</td>
              <td class="muted">${esc(r.publisher_id)} · ${esc(r.geo)} · ${esc(r.device)}</td>
              <td>${r.filled ? esc(r.winner) : '<span class="muted">Unfilled</span>'}</td>
              <td class="num">${r.filled ? fmtMoney(r.price) : '—'}</td>
              <td><button class="btn sec" data-rid="${esc(r.request_id)}" type="button" style="padding:3px 8px;font-size:12px">Inspect</button></td>
            </tr>`).join('')}
          </tbody>
        </table>`;
      host.querySelectorAll('button[data-rid]').forEach(b => {
        b.onclick = () => {
          document.getElementById('ins-rid').value = b.dataset.rid;
          loadStored(b.dataset.rid);
        };
      });
    } catch { host.innerHTML = ''; }
  };

  document.getElementById('ins-lookup').onsubmit = async e => {
    e.preventDefault();
    const rid = document.getElementById('ins-rid').value.trim();
    if (rid) await loadStored(rid);
  };

  document.getElementById('ins-form').onsubmit = e => { e.preventDefault(); run(); };
  const preRid = sessionStorage.getItem('adpulse_inspect_rid');
  if (preRid) {
    sessionStorage.removeItem('adpulse_inspect_rid');
    document.getElementById('ins-rid').value = preRid;
    await loadStored(preRid);
  } else {
    await run();
  }
  await loadRecent();
}
