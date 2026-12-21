import { CONFIG, auth, state } from '../config.js';
import { api, esc, fmtMoney, fmtPct } from '../api.js';

export async function renderBidder(root) {
  document.getElementById('page-title').textContent = 'Live bidding';
  document.getElementById('page-sub').textContent = 'Compare open lots, plan your bidding strategy from market clearing prices, and place manual or auto-proxy bids.';
  let lots = [];
  try {
    lots = await api('/api/v1/lots');
  } catch {
    state.usingDemo = true;
    root.innerHTML = '<div class="sum">Backend not reachable. Start the FastAPI server and PostgreSQL to join live bidding.</div>';
    return;
  }
  if (!lots.length) {
    root.innerHTML = '<div class="sum">No lots available yet. Ask an admin to create one.</div>';
    return;
  }

  const savedLot = sessionStorage.getItem('adpulse_selected_lot');
  const firstOpen = lots.find(l => l.status === 'open');
  let activeId = (savedLot && lots.some(l => l.lot_id === savedLot))
    ? savedLot
    : (firstOpen ? firstOpen.lot_id : lots[0].lot_id);
  sessionStorage.removeItem('adpulse_selected_lot');
  let snap = null;
  let strat = null;
  let serverOffsetMs = 0;

  const openLots = lots.filter(l => l.status === 'open' || l.status === 'pending');
  const bestValueLot = openLots.slice().sort((a, b) => {
    const pa = (a.high_bid_cents ?? a.floor_cents) / Math.max(1, (a.expected_rev ?? 1) * 100);
    const pb = (b.high_bid_cents ?? b.floor_cents) / Math.max(1, (b.expected_rev ?? 1) * 100);
    return pa - pb;
  })[0];

  root.innerHTML = `
    <div class="toolbar">
      <div class="field">
        <label for="lot-sel">Select lot</label>
        <select id="lot-sel">${lots.map(l => `<option value="${esc(l.lot_id)}" ${l.lot_id === activeId ? 'selected' : ''}>${esc(l.title)} (${esc(l.status)})</option>`).join('')}</select>
      </div>
      <button id="lot-refresh" class="btn sec" type="button">Refresh</button>
      ${bestValueLot ? `<button id="lot-best" class="btn sec" type="button">Best value: ${esc(bestValueLot.title.slice(0, 24))}</button>` : ''}
    </div>
    <div class="admin-grid">
      <div id="lot-stage"></div>
      <aside id="strat-box" class="model-box" aria-live="polite"></aside>
    </div>`;

  const updateForecast = async (bidDollars) => {
    const fcEl = document.getElementById('bid-forecast');
    if (!fcEl || !snap) return;
    try {
      const q = `?publisher_id=${encodeURIComponent(snap.publisher_id)}&geo=${encodeURIComponent(snap.geo)}&device=${encodeURIComponent(snap.device)}&hour=${snap.hour}&bid=${bidDollars}`;
      const fc = await api('/api/v1/forecast' + q);
      const hist = fc.sample_n > 0 && fc.hist_win_rate !== null
        ? `Historical win rate at ${fmtMoney(bidDollars)} for ${esc(snap.geo)}/${esc(snap.device)}: <b>${fmtPct(fc.hist_win_rate)}</b> (${fc.sample_n} settled auctions).`
        : `No settled auctions yet for ${esc(snap.geo)}/${esc(snap.device)}.`;
      fcEl.innerHTML = `${hist} Model recommended floor: <b>${fmtMoney(fc.recommended_floor)}</b>.`;
    } catch {
      fcEl.textContent = '';
    }
  };

  const drawStrategy = () => {
    const box = document.getElementById('strat-box');
    if (!box || !strat || !snap) return;
    const zoneCls = strat.zone === 'Bargain' ? 'open' : strat.zone === 'Fair value' ? 'paused' : 'closed';
    const setProxyInput = cents => {
      const inp = document.getElementById('proxy-amt');
      if (inp) inp.value = (cents / 100).toFixed(2);
      updateForecast(cents / 100);
    };
    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
        <h2 style="margin:0">Strategy planner</h2>
        <span class="lot-pill ${zoneCls}">${esc(strat.zone)}</span>
      </div>
      <div class="muted" style="margin-top:4px">${strat.sample_n >= 5 ? `Based on ${strat.sample_n} settled ${esc(snap.geo)}/${esc(snap.device)} auctions.` : 'Estimated from ML segment floor (few settled auctions yet).'}</div>
      <div class="mb-sec">
        <div class="mb-title">Market price bands</div>
        <div class="mb-row"><span>Bargain (25th pct)</span><b>${fmtMoney(strat.p25)}</b></div>
        <div class="mb-row"><span>Fair value (median)</span><b>${fmtMoney(strat.p50)}</b></div>
        <div class="mb-row"><span>Ceiling (75th pct)</span><b>${fmtMoney(strat.p75)}</b></div>
      </div>
      <div class="mb-sec">
        <div class="mb-title">Competition &amp; timing</div>
        <div class="mb-row"><span>Active bidders</span><b>${strat.unique_bidders} (${strat.bid_count} bids)</b></div>
        <div class="mb-row"><span>ML reserve floor</span><b>${fmtMoney(strat.recommended_floor)}</b></div>
        <div class="muted" style="margin-top:6px">${esc(strat.verdict)}</div>
      </div>
      <div class="mb-sec">
        <div class="mb-title">Choose auto-bid ceiling</div>
        <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">
          <button id="st-low" class="btn sec" type="button" style="padding:4px 9px;font-size:12px">Bargain ${fmtMoney(strat.conservative_max_cents / 100)}</button>
          <button id="st-mid" class="btn" type="button" style="padding:4px 9px;font-size:12px">Balanced ${fmtMoney(strat.suggested_max_cents / 100)}</button>
          <button id="st-high" class="btn sec" type="button" style="padding:4px 9px;font-size:12px">Assertive ${fmtMoney(strat.aggressive_max_cents / 100)}</button>
        </div>
        <div class="muted" style="margin-top:6px">Auto-bid only pays +1 increment above the next competitor, never your full max.</div>
      </div>`;
    document.getElementById('st-low').onclick = () => setProxyInput(strat.conservative_max_cents);
    document.getElementById('st-mid').onclick = () => setProxyInput(strat.suggested_max_cents);
    document.getElementById('st-high').onclick = () => setProxyInput(strat.aggressive_max_cents);
  };

  const drawStage = () => {
    if (!snap) return;
    const stage = document.getElementById('lot-stage');
    if (!stage) return;
    const curCents = snap.high_bid_cents !== null ? snap.high_bid_cents : snap.floor_cents;
    const minNext = snap.high_bid_cents !== null ? snap.high_bid_cents + snap.min_inc_cents : snap.floor_cents;
    const isLeading = auth.user && snap.high_bidder_id === auth.user.user_id;
    const hasBid = auth.user && Array.isArray(snap.bids) && snap.bids.some(b => b.user_id === auth.user.user_id);

    let youStatus = 'Watching';
    if (snap.status === 'closed') youStatus = isLeading ? 'You won' : 'Closed';
    else if (isLeading) youStatus = 'You are leading';
    else if (hasBid) youStatus = 'Outbid';

    const fmtLeft = () => {
      if (snap.status !== 'open' || !snap.ends_at) return '—';
      const ms = Date.parse(snap.ends_at) - (Date.now() + serverOffsetMs);
      if (ms <= 0) return '00:00';
      const s = Math.ceil(ms / 1000);
      return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
    };

    const minDollars = (minNext / 100).toFixed(2);
    const defaultProxy = strat ? (strat.suggested_max_cents / 100).toFixed(2) : ((minNext + snap.min_inc_cents * 4) / 100).toFixed(2);
    stage.innerHTML = `
      <div class="section" style="padding-top:0;display:flex;justify-content:space-between;align-items:center;gap:12px">
        <div>
          <h2 style="font-family:var(--serif);font-size:20px;margin:0">${esc(snap.title)}</h2>
          <div class="muted">${esc(snap.description || '')} · Segment: <b>${esc(snap.publisher_id)} / ${esc(snap.geo)} / ${esc(snap.device)} / ${snap.hour}:00</b></div>
        </div>
        <span class="lot-pill ${esc(snap.status)}">${esc(snap.status)}</span>
      </div>
      <div class="figures">
        <div class="figure"><div class="lbl">${snap.high_bid_cents !== null ? 'Current high bid' : 'Reserve floor'}</div><b>${fmtMoney(curCents / 100)}</b></div>
        <div class="figure"><div class="lbl">Minimum next bid</div><b>${fmtMoney(minNext / 100)}</b></div>
        <div class="figure"><div class="lbl">High bidder</div><b>${esc(snap.high_bidder_name || 'None')}</b><div class="delta">${esc(youStatus)}</div></div>
        <div class="figure"><div class="lbl">Time remaining</div><b id="lot-cd">${fmtLeft()}</b></div>
        <div class="figure"><div class="lbl">Updates</div><b>v${snap.version}</b><div class="delta">WebSocket live</div></div>
      </div>
      <div class="section">
        <form id="bid-form" class="toolbar" style="border-bottom:0;padding:0">
          <div class="field"><label for="bid-amt">Manual bid ($)</label><input id="bid-amt" type="number" step="0.01" min="${minDollars}" value="${minDollars}" style="width:110px"></div>
          <button class="btn" type="submit" ${snap.status !== 'open' ? 'disabled' : ''}>Place bid</button>
          <button id="qb-1" class="btn sec" type="button" ${snap.status !== 'open' ? 'disabled' : ''}>+${fmtMoney(snap.min_inc_cents / 100)}</button>
          <button id="qb-2" class="btn sec" type="button" ${snap.status !== 'open' ? 'disabled' : ''}>+${fmtMoney((snap.min_inc_cents * 5) / 100)}</button>
        </form>
        <form id="proxy-form" class="toolbar" style="border-bottom:0;padding:12px 0 0">
          <div class="field"><label for="proxy-amt">Auto-bid max ($)</label><input id="proxy-amt" type="number" step="0.01" min="${minDollars}" value="${defaultProxy}" style="width:110px"></div>
          <button class="btn sec" type="submit" ${snap.status !== 'open' ? 'disabled' : ''}>Set auto-bid</button>
        </form>
        ${snap.status !== 'open' ? `<div class="sum" style="margin-top:10px">This lot is currently <b>${esc(snap.status)}</b>. Bidding opens when an Admin clicks <b>Start</b> (or select an <b>open</b> lot above).</div>` : ''}
        <div id="bid-forecast" class="muted" style="margin-top:10px"></div>
        <div id="bid-err" class="err-msg"></div>
      </div>
      <div class="section">
        <h2 class="section-h">Live bid feed</h2>
        <table>
          <thead><tr><th>Time</th><th>Bidder</th><th class="num">Amount</th></tr></thead>
          <tbody>
            ${(snap.bids || []).map(b => `<tr><td>${esc(new Date(b.ts).toLocaleTimeString())}</td><td>${esc(b.user_name)}</td><td class="num">${fmtMoney(b.amount_cents / 100)}</td></tr>`).join('') || '<tr><td colspan="3" class="muted">No bids placed yet.</td></tr>'}
          </tbody>
        </table>
      </div>`;

    if (state.lotTimer) clearInterval(state.lotTimer);
    state.lotTimer = setInterval(() => {
      const cd = document.getElementById('lot-cd');
      if (cd) cd.textContent = fmtLeft();
    }, 500);

    const submitBid = async cents => {
      const bidId = crypto.randomUUID ? crypto.randomUUID() : '00000000-0000-4000-8000-' + String(Date.now()).padStart(12, '0');
      try {
        snap = await api(`/api/v1/lots/${activeId}/bid`, {method: 'POST', body: JSON.stringify({bid_id: bidId, amount_cents: cents})});
        strat = await api(`/api/v1/strategy/${activeId}`);
        drawStage();
        drawStrategy();
      } catch (err) {
        const el = document.getElementById('bid-err');
        if (el) el.textContent = err.message;
      }
    };

    const bf = document.getElementById('bid-form');
    const bidInput = document.getElementById('bid-amt');
    bf.onsubmit = e => { e.preventDefault(); submitBid(Math.round((+bidInput.value || 0) * 100)); };
    bidInput.oninput = () => updateForecast(+bidInput.value || 0);
    document.getElementById('qb-1').onclick = () => submitBid(minNext);
    document.getElementById('qb-2').onclick = () => submitBid(minNext + snap.min_inc_cents * 4);

    document.getElementById('proxy-form').onsubmit = async e => {
      e.preventDefault();
      const maxCents = Math.round((+document.getElementById('proxy-amt').value || 0) * 100);
      try {
        snap = await api(`/api/v1/lots/${activeId}/proxy`, {method: 'POST', body: JSON.stringify({max_cents: maxCents})});
        strat = await api(`/api/v1/strategy/${activeId}`);
        drawStage();
        drawStrategy();
      } catch (err) {
        const el = document.getElementById('bid-err');
        if (el) el.textContent = err.message;
      }
    };

    updateForecast(+minDollars);
  };

  const connectLot = async id => {
    activeId = id;
    const sel = document.getElementById('lot-sel');
    if (sel) sel.value = id;
    if (state.lotWs) { try { state.lotWs.close(); } catch {} state.lotWs = null; }
    [snap, strat] = await Promise.all([
      api(`/api/v1/lots/${id}`),
      api(`/api/v1/strategy/${id}`).catch(() => null)
    ]);
    if (snap.server_now) serverOffsetMs = Date.parse(snap.server_now) - Date.now();
    drawStage();
    drawStrategy();
    const wsBase = CONFIG.apiBase.replace(/^http/, 'ws').replace(/\/$/, '');
    state.lotWs = new WebSocket(`${wsBase}/ws/lots/${id}`);
    state.lotWs.onmessage = async ev => {
      const next = JSON.parse(ev.data);
      if (next.server_now) serverOffsetMs = Date.parse(next.server_now) - Date.now();
      if (!snap || next.version >= snap.version) {
        snap = next;
        try { strat = await api(`/api/v1/strategy/${id}`); } catch {}
        drawStage();
        drawStrategy();
      }
    };
  };

  document.getElementById('lot-sel').onchange = e => connectLot(e.target.value);
  document.getElementById('lot-refresh').onclick = () => connectLot(activeId);
  const bestBtn = document.getElementById('lot-best');
  if (bestBtn && bestValueLot) bestBtn.onclick = () => connectLot(bestValueLot.lot_id);
  await connectLot(activeId);
}
