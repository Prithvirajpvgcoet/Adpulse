import { CONFIG, state } from '../config.js';
import { api, load, setChip, esc, fmtMoney, fmtPct, fmtInt, demoStats } from '../api.js';

export async function renderPerformance(root) {
  document.getElementById('page-title').textContent = 'Performance';
  document.getElementById('page-sub').textContent = 'Live logging queue figures and three-configuration latency ablation from benchmarks.csv.';
  let benchRows = null;

  const illustrative = [
    {config: 'baseline', n: 19500, concurrency: 200, throughput_rps: 980, p50_ms: 82.0, p95_ms: 141.0, p99_ms: 196.0, errors: 0, fill_rate: 0.61},
    {config: 'concurrent', n: 19500, concurrency: 200, throughput_rps: 1850, p50_ms: 28.0, p95_ms: 48.0, p99_ms: 56.0, errors: 0, fill_rate: 0.61},
    {config: 'optimized', n: 19500, concurrency: 200, throughput_rps: 2450, p50_ms: 25.0, p95_ms: 44.0, p99_ms: 52.0, errors: 0, fill_rate: 0.61}
  ];

  const renderStats = async () => {
    state.usingDemo = false;
    const st = await load(CONFIG.paths.stats, demoStats);
    setChip();
    const qd = st.queue_depth !== undefined ? fmtInt(st.queue_depth) : '—';
    const dr = st.dropped !== undefined ? fmtInt(st.dropped) : '0';
    const el = document.getElementById('perf-stats');
    if (el) {
      el.innerHTML = `
        <div class="figure"><div class="lbl">Logging mode</div><b>${esc(st.mode || '—')}</b></div>
        <div class="figure"><div class="lbl">Queue depth</div><b>${qd}</b></div>
        <div class="figure"><div class="lbl">Rows written</div><b>${fmtInt(st.written || 0)}</b></div>
        <div class="figure"><div class="lbl">Dropped</div><b>${dr}</b></div>
        <div class="figure"><div class="lbl">Failed</div><b>${fmtInt(st.failed || 0)}</b></div>`;
    }
  };

  const renderTable = () => {
    const list = benchRows || illustrative;
    const maxP99 = Math.max(...list.map(r => +r.p99_ms || 1), 1);
    document.getElementById('perf-tbl').innerHTML = `
      <table>
        <thead><tr><th>Config</th><th class="num">Throughput (rps)</th><th class="num">p50 (ms)</th><th class="num">p95 (ms)</th><th class="num">p99 (ms)</th><th class="num">Fill rate</th></tr></thead>
        <tbody>
          ${list.map(r => `<tr>
            <td><b>${esc(r.config)}</b></td>
            <td class="num">${fmtInt(r.throughput_rps)}</td>
            <td class="num">${(+r.p50_ms).toFixed(1)}</td>
            <td class="num">${(+r.p95_ms).toFixed(1)}</td>
            <td class="num"><div class="bar-cell"><span class="p99-bar" style="width:${Math.max(4, (+r.p99_ms / maxP99) * 110).toFixed(0)}px"></span><span>${(+r.p99_ms).toFixed(1)}</span></div></td>
            <td class="num">${fmtPct(r.fill_rate)}</td>
          </tr>`).join('')}
        </tbody>
      </table>
      <p class="muted" style="margin-top:8px">${benchRows ? 'Showing median per configuration from loaded benchmarks.csv.' : 'Illustrative placeholder numbers shown until results/benchmarks.csv is loaded.'}</p>`;
  };

  root.innerHTML = `
    <div id="perf-stats" class="figures"></div>
    <div class="section">
      <div class="toolbar" style="border-bottom:0;padding-top:0">
        <div class="field"><label for="csv-pick">Load results/benchmarks.csv</label><input id="csv-pick" type="file" accept=".csv"></div>
      </div>
      <div id="perf-tbl"></div>
    </div>
    <div class="section">
      <h2 class="section-h">Compare two runs (PostgreSQL)</h2>
      <div id="perf-cmp"></div>
    </div>`;

  const renderCompare = async () => {
    const host = document.getElementById('perf-cmp');
    let runs = [];
    try { runs = await api('/api/v1/metrics/compare'); } catch { host.innerHTML = '<p class="muted">Start the backend to compare stored run tags.</p>'; return; }
    if (runs.length < 2) { host.innerHTML = '<p class="muted">Need at least two distinct run_tags in auctions to compare.</p>'; return; }
    let tagA = runs[runs.length - 1].run_tag, tagB = runs[0].run_tag;
    const draw = () => {
      const a = runs.find(r => r.run_tag === tagA) || runs[0];
      const b = runs.find(r => r.run_tag === tagB) || runs[0];
      const row = (lbl, va, vb, fmt, unit = '') => {
        const d = (vb ?? 0) - (va ?? 0);
        const sign = d > 0 ? '+' : '';
        return `<tr><td>${lbl}</td><td class="num">${fmt(va)}${unit}</td><td class="num">${fmt(vb)}${unit}</td><td class="num">${sign}${fmt(d)}${unit}</td></tr>`;
      };
      host.innerHTML = `
        <div class="toolbar" style="padding-top:0;border-bottom:0">
          <div class="field"><label for="cmp-a">Run A</label><select id="cmp-a">${runs.map(r => `<option value="${esc(r.run_tag)}" ${r.run_tag === tagA ? 'selected' : ''}>${esc(r.run_tag)}</option>`).join('')}</select></div>
          <div class="field"><label for="cmp-b">Run B</label><select id="cmp-b">${runs.map(r => `<option value="${esc(r.run_tag)}" ${r.run_tag === tagB ? 'selected' : ''}>${esc(r.run_tag)}</option>`).join('')}</select></div>
        </div>
        <table>
          <thead><tr><th>Metric</th><th class="num">${esc(a.run_tag)}</th><th class="num">${esc(b.run_tag)}</th><th class="num">Delta (B - A)</th></tr></thead>
          <tbody>
            ${row('Auctions', a.auctions, b.auctions, fmtInt)}
            ${row('Fill rate', (a.fill_rate || 0) * 100, (b.fill_rate || 0) * 100, v => (+v).toFixed(1), '%')}
            ${row('Avg price', a.avg_price || 0, b.avg_price || 0, fmtMoney)}
            ${row('p50 latency', a.p50_ms || 0, b.p50_ms || 0, v => (+v).toFixed(1), ' ms')}
            ${row('p95 latency', a.p95_ms || 0, b.p95_ms || 0, v => (+v).toFixed(1), ' ms')}
            ${row('p99 latency', a.p99_ms || 0, b.p99_ms || 0, v => (+v).toFixed(1), ' ms')}
          </tbody>
        </table>`;
      document.getElementById('cmp-a').onchange = e => { tagA = e.target.value; draw(); };
      document.getElementById('cmp-b').onchange = e => { tagB = e.target.value; draw(); };
    };
    draw();
  };

  document.getElementById('csv-pick').onchange = async e => {
    const f = e.target.files[0];
    if (!f) return;
    const text = await f.text();
    const lines = text.trim().split(/\r?\n/);
    const hdr = lines[0].split(',').map(s => s.trim());
    const byCfg = new Map();
    for (let i = 1; i < lines.length; i++) {
      if (!lines[i].trim()) continue;
      const cols = lines[i].split(',');
      const row = {};
      hdr.forEach((h, idx) => row[h] = cols[idx]);
      const arr = byCfg.get(row.config) || [];
      arr.push(row);
      byCfg.set(row.config, arr);
    }
    const med = arr => { const s = arr.slice().sort((a, b) => a - b); return s[Math.floor(s.length / 2)] || 0; };
    benchRows = Array.from(byCfg.entries()).map(([cfg, arr]) => ({
      config: cfg,
      throughput_rps: med(arr.map(r => +r.throughput_rps)),
      p50_ms: med(arr.map(r => +r.p50_ms)),
      p95_ms: med(arr.map(r => +r.p95_ms)),
      p99_ms: med(arr.map(r => +r.p99_ms)),
      fill_rate: med(arr.map(r => +r.fill_rate))
    }));
    renderTable();
  };

  renderTable();
  await renderStats();
  await renderCompare();
  state.perfTimer = setInterval(() => { if (!document.hidden) renderStats(); }, 5000);
}
