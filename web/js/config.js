export const store = {
  get: k => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch {} }
};

export const defaultBase =
  (location.origin && location.origin !== 'null') ? location.origin : 'http://localhost:8000';

export const CONFIG = {
  apiBase: store.get('adpulse_api') || defaultBase,
  forceDemo: store.get('adpulse_demo') === '1',
  timeoutMs: 50,
  paths: {
    bid: '/bid?debug=1',
    stats: '/stats',
    floor: '/recommend-floor',
    timeseries: '/api/v1/metrics/timeseries',
    breakdown: '/api/v1/metrics/breakdown',
    alerts: '/api/v1/alerts'
  }
};

export const PUBS = [
  ['p1','NewsDaily'],['p2','SportsHub'],['p3','GameZone'],['p4','CookBook'],['p5','TechBlog'],
  ['p6','CityGuide'],['p7','MemeFeed'],['p8','StreamTV'],['p9','AppNest'],['p10','QuizTime']
];
export const GEOS = ['US','UK','DE','IN'];
export const DEVS = ['ctv','mobile_app','mobile_web','desktop'];
export const GEO_M = {US:1.6, UK:1.3, DE:1.2, IN:0.5};
export const DEV_M = {ctv:1.8, mobile_app:1.3, mobile_web:1.0, desktop:0.9};

export const state = {
  usingDemo: false,
  perfTimer: null,
  lotWs: null,
  lotTimer: null,
};

export const auth = {
  token: store.get('adpulse_token') || '',
  user: (() => { try { return JSON.parse(store.get('adpulse_user') || 'null'); } catch { return null; } })(),
  set(token, user) {
    this.token = token || '';
    this.user = user || null;
    store.set('adpulse_token', this.token);
    store.set('adpulse_user', this.user ? JSON.stringify(this.user) : '');
  }
};
