import { auth } from './config.js';
import { esc, setChip } from './api.js';
import { renderBidder } from './views/bidder.js';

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

renderBidder(document.getElementById('view')).then(() => setChip());
