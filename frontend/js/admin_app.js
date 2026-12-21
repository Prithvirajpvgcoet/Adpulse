import { CONFIG, defaultBase, store, state, auth } from './config.js';
import { esc, setChip } from './api.js';
import { renderOverview } from './views/overview.js';
import { renderReports } from './views/reports.js';
import { renderInspector } from './views/inspector.js';
import { renderFloors } from './views/floors.js';
import { renderPerformance } from './views/performance.js';
import { renderAdmin } from './views/admin.js';

if (!auth.token || !auth.user) {
  location.replace('index.html');
} else if (auth.user.role !== 'admin') {
  location.replace('customer.html');
}

function renderAuthBox() {
  const el = document.getElementById('auth-box');
  if (!el || !auth.user) return;
  el.innerHTML = `<div style="font-weight:600">${esc(auth.user.name)} <span class="muted">(${esc(auth.user.role)})</span></div>
    <button id="btn-logout" class="btn sec" type="button" style="margin-top:6px;padding:4px 10px;font-size:12px">Sign out</button>`;
  document.getElementById('btn-logout').onclick = () => {
    auth.set('', null);
    location.replace('index.html');
  };
}

const VIEWS = {
  overview: renderOverview,
  reports: renderReports,
  inspector: renderInspector,
  floors: renderFloors,
  performance: renderPerformance,
  admin: renderAdmin,
};

async function route() {
  if (state.perfTimer) { clearInterval(state.perfTimer); state.perfTimer = null; }
  const h = (location.hash || '#overview').replace('#', '');
  const key = VIEWS[h] ? h : 'overview';
  document.querySelectorAll('.nav-item').forEach(a => {
    if (a.dataset.route === key) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  state.usingDemo = false;
  await VIEWS[key](document.getElementById('view'));
  setChip();
}

const apiInput = document.getElementById('api-base');
const demoChk = document.getElementById('force-demo');
apiInput.value = CONFIG.apiBase;
demoChk.checked = CONFIG.forceDemo;
apiInput.onchange = () => {
  CONFIG.apiBase = apiInput.value.trim() || defaultBase;
  store.set('adpulse_api', CONFIG.apiBase);
  route();
};
demoChk.onchange = () => {
  CONFIG.forceDemo = demoChk.checked;
  store.set('adpulse_demo', CONFIG.forceDemo ? '1' : '0');
  route();
};

window.addEventListener('hashchange', route);
renderAuthBox();
route();
