import { CONFIG, defaultBase, store, state, auth } from './config.js';
import { esc, setChip } from './api.js';
import { renderOverview } from './views/overview.js';
import { renderReports } from './views/reports.js';
import { renderInspector } from './views/inspector.js';
import { renderFloors } from './views/floors.js';
import { renderPerformance } from './views/performance.js';
import { renderAdmin } from './views/admin.js';
import { renderAuth } from './views/auth.js';
import { renderBidder } from './views/bidder.js';

function renderAuthBox() {
  const el = document.getElementById('auth-box');
  if (!el) return;
  if (auth.user) {
    el.innerHTML = `<div style="font-weight:600">${esc(auth.user.name)} <span class="muted">(${esc(auth.user.role)})</span></div>
      <button id="btn-logout" class="btn sec" type="button" style="margin-top:6px;padding:4px 10px;font-size:12px">Sign out</button>`;
    document.getElementById('btn-logout').onclick = () => {
      auth.set('', null);
      renderAuthBox();
      route();
    };
  } else {
    el.innerHTML = `<div class="muted">Not signed in</div>
      <a href="#login" class="btn sec" style="display:inline-block;margin-top:6px;padding:4px 10px;font-size:12px;text-decoration:none">Sign in</a>`;
  }
}

const VIEWS = {
  overview: renderOverview,
  reports: renderReports,
  inspector: renderInspector,
  floors: renderFloors,
  performance: renderPerformance,
  admin: renderAdmin,
  login: root => renderAuth(root, renderAuthBox),
  bidder: renderBidder,
};

async function route() {
  if (state.perfTimer) { clearInterval(state.perfTimer); state.perfTimer = null; }
  if (state.lotTimer) { clearInterval(state.lotTimer); state.lotTimer = null; }
  if (state.lotWs) { try { state.lotWs.close(); } catch {} state.lotWs = null; }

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
