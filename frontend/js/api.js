import { CONFIG, auth, state, PUBS, GEOS, DEVS, GEO_M, DEV_M } from './config.js';

export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

export function setChip() {
  const el = document.getElementById('status-chip');
  if (!el) return;
  if (state.usingDemo || CONFIG.forceDemo) {
    el.className = 'chip demo';
    el.textContent = 'Sample data';
  } else {
    el.className = 'chip live';
    el.textContent = 'Live';
  }
}

export async function api(path, opts = {}) {
  const ctl = new AbortController();
  const id = setTimeout(() => ctl.abort(), 3500);
  try {
    const headers = {'Content-Type': 'application/json', ...(opts.headers || {})};
    if (auth.token) headers['Authorization'] = 'Bearer ' + auth.token;
    const res = await fetch(CONFIG.apiBase.replace(/\/$/, '') + path, {
      ...opts,
      headers,
      signal: ctl.signal
    });
    if (!res.ok) {
      let msg = 'HTTP ' + res.status;
      try { const j = await res.json(); if (j.detail) msg = j.detail; } catch {}
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return await res.json();
  } finally {
    clearTimeout(id);
  }
}

export async function load(path, demoFn, opts) {
  if (!CONFIG.forceDemo) {
    try { return await api(path, opts); } catch {}
  }
  state.usingDemo = true;
  return demoFn();
}

export const fmtMoney = v => '$' + Number(v || 0).toLocaleString(undefined, {minimumFractionDigits:2, maximumFractionDigits:2});
export const fmtPct = v => (Number(v || 0) * 100).toFixed(1) + '%';
export const fmtInt = v => Math.round(Number(v || 0)).toLocaleString();
export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

export function seededRand(seed) {
  let s = seed >>> 0;
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
}

export function demoTimeseries() {
  const r = seededRand(42);
  const out = [];
  for (let i = 0; i < 60; i++) {
    const hh = String(14 + Math.floor(i / 60)).padStart(2, '0');
    const mm = String(i % 60).padStart(2, '0');
    const drop = (i >= 40 && i <= 43);
    const fill = drop ? 0.50 + r() * 0.02 : 0.62 + (r() - 0.5) * 0.05;
    const req = 880 + Math.round((r() - 0.5) * 90);
    const rev = req * fill * (0.92 + r() * 0.08);
    const p99 = 52 + Math.round(r() * 8);
    out.push({t: `${hh}:${mm}`, req, fill: +fill.toFixed(4), rev: +rev.toFixed(2), p99});
  }
  return out;
}

export function demoBreakdown() {
  const r = seededRand(7);
  const rows = [];
  for (const [pid, pname] of PUBS) {
    for (const geo of GEOS) {
      for (const dev of DEVS) {
        const auc = 150 + Math.round(r() * 320);
        const fill = clamp(0.45 + 0.1 * GEO_M[geo] + (r() - 0.5) * 0.1, 0.25, 0.88);
        const filled = Math.round(auc * fill);
        const rev = +(filled * (0.65 + 0.35 * GEO_M[geo] * DEV_M[dev] * 0.6)).toFixed(2);
        rows.push({publisher: pname, publisher_id: pid, geo, device: dev, auctions: auc, filled, fill: filled / auc, revenue: rev});
      }
    }
  }
  return rows;
}

export function demoAlerts() {
  return [
    {bidder: 'A', timeout_rate: 0.028},
    {bidder: 'B', timeout_rate: 0.031},
    {bidder: 'C', timeout_rate: 0.029},
    {bidder: 'D', timeout_rate: 0.062}
  ];
}

export function demoStats() {
  return {mode: 'batched', queue_depth: 0, dropped: 0, written: 20000, failed: 0};
}
