import { CONFIG, defaultBase, store, auth } from './config.js';
import { api, esc } from './api.js';

if (auth.token && auth.user) {
  location.replace(auth.user.role === 'admin' ? 'admin.html' : 'customer.html');
}

const apiInput = document.getElementById('api-base');
apiInput.value = CONFIG.apiBase;
apiInput.onchange = () => {
  CONFIG.apiBase = apiInput.value.trim() || defaultBase;
  store.set('adpulse_api', CONFIG.apiBase);
};

const root = document.getElementById('login-root');
let mode = 'login';

function draw(errText = '') {
  root.innerHTML = `
    <div class="auth-card" style="margin-top:0">
      <div class="auth-tabs">
        <button id="tab-login" class="btn ${mode === 'login' ? '' : 'sec'}" type="button">Sign in</button>
        <button id="tab-reg" class="btn ${mode === 'register' ? '' : 'sec'}" type="button">Create customer account</button>
      </div>
      <form id="auth-form">
        ${mode === 'register' ? '<div class="field" style="margin-bottom:10px"><label for="au-name">Name</label><input id="au-name" type="text" required></div>' : ''}
        <div class="field" style="margin-bottom:10px"><label for="au-email">Email</label><input id="au-email" type="text" required></div>
        <div class="field" style="margin-bottom:12px"><label for="au-pw">Password</label><input id="au-pw" type="password" required></div>
        <button class="btn" type="submit">${mode === 'login' ? 'Sign in' : 'Register'}</button>
        ${mode === 'login' ? `
          <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">
            <button id="fill-cust" class="btn sec" type="button" style="font-size:12px;padding:4px 9px">Demo customer</button>
            <button id="fill-adm" class="btn sec" type="button" style="font-size:12px;padding:4px 9px">Demo admin</button>
          </div>` : ''}
        <div id="au-err" class="err-msg">${esc(errText)}</div>
      </form>
    </div>`;

  document.getElementById('tab-login').onclick = () => { mode = 'login'; draw(); };
  document.getElementById('tab-reg').onclick = () => { mode = 'register'; draw(); };
  if (mode === 'login') {
    document.getElementById('fill-cust').onclick = () => {
      document.getElementById('au-email').value = 'alice@adpulse.local';
      document.getElementById('au-pw').value = 'bidder123';
    };
    document.getElementById('fill-adm').onclick = () => {
      document.getElementById('au-email').value = 'admin@adpulse.local';
      document.getElementById('au-pw').value = 'admin123';
    };
  }
  document.getElementById('auth-form').onsubmit = async e => {
    e.preventDefault();
    try {
      const path = mode === 'login' ? '/auth/login' : '/auth/register';
      const payload = {
        email: document.getElementById('au-email').value,
        password: document.getElementById('au-pw').value
      };
      if (mode === 'register') payload.name = document.getElementById('au-name').value;
      const res = await api(path, {method: 'POST', body: JSON.stringify(payload)});
      auth.set(res.token, res.user);
      location.replace(res.user.role === 'admin' ? 'admin.html' : 'customer.html');
    } catch (err) { draw(err.message); }
  };
}

draw();
