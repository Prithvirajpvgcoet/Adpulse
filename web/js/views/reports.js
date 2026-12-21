import { CONFIG } from '../config.js';
import { load, esc, fmtMoney, fmtPct, fmtInt, demoBreakdown } from '../api.js';

export async function renderReports(root) {
  document.getElementById('page-title').textContent = 'Reports';
  document.getElementById('page-sub').textContent = 'Auctions, weighted fill rate, revenue and average price grouped by publisher, country or device.';
  const raw = await load(CONFIG.paths.breakdown, demoBreakdown);
  const rows = Array.isArray(raw) ? raw : [];
  let groupBy = 'publisher', sortCol = 'revenue', sortAsc = false;

  const render = () => {
    const m = new Map();
    for (const r of rows) {
      const key = groupBy === 'publisher' ? (r.publisher || r.publisher_id) : r[groupBy];
      const o = m.get(key) || {key, auctions: 0, filled: 0, revenue: 0};
      o.auctions += +r.auctions || 0;
      o.filled += +r.filled || 0;
      o.revenue += +r.revenue || 0;
      m.set(key, o);
    }
    const list = Array.from(m.values()).map(o => ({
      ...o,
      fill: o.auctions ? o.filled / o.auctions : 0,
      avg_price: o.filled ? o.revenue / o.filled : 0
    }));
    list.sort((a, b) => {
      const va = a[sortCol], vb = b[sortCol];
      const cmp = typeof va === 'string' ? va.localeCompare(vb) : va - vb;
      return sortAsc ? cmp : -cmp;
    });
    const arrow = c => sortCol === c ? (sortAsc ? ' ▲' : ' ▼') : '';

    root.innerHTML = `
      <div class="toolbar">
        <div class="field">
          <label for="rep-dim">Group by</label>
          <select id="rep-dim">
            <option value="publisher" ${groupBy === 'publisher' ? 'selected' : ''}>Publisher</option>
            <option value="geo" ${groupBy === 'geo' ? 'selected' : ''}>Country</option>
            <option value="device" ${groupBy === 'device' ? 'selected' : ''}>Device</option>
          </select>
        </div>
        <button id="rep-csv" class="btn sec" type="button">Export CSV</button>
      </div>
      <table>
        <thead><tr>
          <th class="sort" data-col="key">${esc(groupBy === 'geo' ? 'Country' : groupBy[0].toUpperCase() + groupBy.slice(1))}${arrow('key')}</th>
          <th class="num sort" data-col="auctions">Auctions${arrow('auctions')}</th>
          <th class="num sort" data-col="fill">Fill rate${arrow('fill')}</th>
          <th class="num sort" data-col="revenue">Revenue${arrow('revenue')}</th>
          <th class="num sort" data-col="avg_price">Avg price${arrow('avg_price')}</th>
        </tr></thead>
        <tbody>
          ${list.map(r => `<tr><td>${esc(r.key)}</td><td class="num">${fmtInt(r.auctions)}</td><td class="num">${fmtPct(r.fill)}</td><td class="num">${fmtMoney(r.revenue)}</td><td class="num">${fmtMoney(r.avg_price)}</td></tr>`).join('') || '<tr><td colspan="5" class="muted">No rows.</td></tr>'}
        </tbody>
      </table>`;

    document.getElementById('rep-dim').onchange = e => { groupBy = e.target.value; render(); };
    root.querySelectorAll('th.sort').forEach(th => {
      th.onclick = () => {
        const c = th.dataset.col;
        if (sortCol === c) sortAsc = !sortAsc; else { sortCol = c; sortAsc = (c === 'key'); }
        render();
      };
    });
    document.getElementById('rep-csv').onclick = () => {
      const hdr = [groupBy, 'auctions', 'filled', 'fill_rate', 'revenue', 'avg_price'].join(',');
      const body = list.map(r => [`"${String(r.key).replace(/"/g, '""')}"`, r.auctions, r.filled, r.fill.toFixed(4), r.revenue.toFixed(2), r.avg_price.toFixed(4)].join(','));
      const blob = new Blob([hdr + '\n' + body.join('\n')], {type: 'text/csv'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `adpulse-report-${groupBy}.csv`;
      a.click();
      URL.revokeObjectURL(a.href);
    };
  };
  render();
}
