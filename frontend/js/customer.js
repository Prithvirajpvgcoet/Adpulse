import { auth, state } from './config.js';
import { esc, setChip } from './api.js';
import { renderBidder } from './views/bidder.js';
import { renderMyBids } from './views/my_bids.js';

if (!auth.token || !auth.user) {
  location.replace('index.html');
}

const box = document.getElementById('auth-box');
if (auth.user) {
  box.innerHTML = `<div style="font-weight:600">${esc(auth.user.name)} <span class="muted">(${esc(auth.user.role)})</span></div>
    <button id="btn-logout" class="btn sec" type="button" style="margin-top:6px;padding:4px 10px;font-size:12px">Sign out</button>`;
  document.getElementById('btn-logout').onclick = () => {
    auth.set('', null);
    location.replace('index.html');
  };
}

const VIEWS = {
  live: renderBidder,
  'my-bids': renderMyBids,
};

async function route() {
  if (state.lotTimer) { clearInterval(state.lotTimer); state.lotTimer = null; }
  if (state.lotWs) { try { state.lotWs.close(); } catch {} state.lotWs = null; }

  const h = (location.hash || '#live').replace('#', '');
  const key = VIEWS[h] ? h : 'live';
  document.querySelectorAll('.nav-item').forEach(a => {
    if (a.dataset.route === key) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  state.usingDemo = false;
  await VIEWS[key](document.getElementById('view'));
  setChip();
}

window.addEventListener('hashchange', route);
route();
