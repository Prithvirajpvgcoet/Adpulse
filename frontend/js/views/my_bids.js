import { api, esc, fmtMoney } from '../api.js';

export async function renderMyBids(root) {
  document.getElementById('page-title').textContent = 'My bids & wins';
  document.getElementById('page-sub').textContent = 'Your active bids, auto-bid ceilings, and won lots settled in PostgreSQL.';

  let rows = [];
  try {
    rows = await api('/api/v1/my-bids');
  } catch (err) {
    root.innerHTML = `<div class="err-msg">${esc(err.message)}</div>`;
    return;
  }

  const wonRows = rows.filter(r => r.outcome === 'Won');
  const wonSpend = wonRows.reduce((a, b) => a + (+b.high_bid_cents || 0), 0);
  const leadingCnt = rows.filter(r => r.outcome === 'Leading').length;

  root.innerHTML = `
    <div class="figures">
      <div class="figure"><div class="lbl">Lots participated</div><b>${rows.length}</b></div>
      <div class="figure"><div class="lbl">Currently leading</div><b>${leadingCnt}</b></div>
      <div class="figure"><div class="lbl">Lots won</div><b>${wonRows.length}</b></div>
      <div class="figure"><div class="lbl">Total won spend</div><b>${fmtMoney(wonSpend / 100)}</b></div>
      <div class="figure"><div class="lbl">Settled source</div><b>PostgreSQL</b></div>
    </div>
    <div class="section">
      <table>
        <thead><tr><th>Lot</th><th>Segment</th><th class="num">My max bid</th><th class="num">Auto-bid</th><th class="num">Current / final</th><th>Status</th><th></th></tr></thead>
        <tbody>
          ${rows.map(r => `<tr>
            <td><b>${esc(r.title)}</b></td>
            <td class="muted">${esc(r.publisher_id)} · ${esc(r.geo)} · ${esc(r.device)}</td>
            <td class="num">${fmtMoney(r.my_max_bid_cents / 100)}</td>
            <td class="num">${r.my_proxy_cents ? fmtMoney(r.my_proxy_cents / 100) : '—'}</td>
            <td class="num">${r.high_bid_cents !== null ? fmtMoney(r.high_bid_cents / 100) : '—'}</td>
            <td><span class="lot-pill ${r.outcome === 'Won' || r.outcome === 'Leading' ? 'open' : 'closed'}">${esc(r.outcome)}</span></td>
            <td><button class="btn sec" data-open="${esc(r.lot_id)}" type="button" style="padding:3px 8px;font-size:12px">Open</button></td>
          </tr>`).join('') || '<tr><td colspan="7" class="muted">You have not placed any bids yet.</td></tr>'}
        </tbody>
      </table>
    </div>`;

  root.querySelectorAll('button[data-open]').forEach(b => {
    b.onclick = () => {
      sessionStorage.setItem('adpulse_selected_lot', b.dataset.open);
      location.hash = '#live';
    };
  });
}
