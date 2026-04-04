/**
 * ninnAInanna — shared auth module
 * Exposes: Auth.init(), Auth.user, Auth.token, Auth.logout(), Auth.openModal()
 */
const Auth = (() => {
  const TOKEN_KEY = 'ninna_token';
  const USER_KEY  = 'ninna_user';

  let _token = localStorage.getItem(TOKEN_KEY);
  let _user  = JSON.parse(localStorage.getItem(USER_KEY) || 'null');

  function _save(token, user) {
    _token = token; _user = user;
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  }

  function logout() {
    _token = null; _user = null;
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    _updateNav();
    _dispatchChange();
  }

  async function authFetch(url, opts = {}) {
    opts.headers = opts.headers || {};
    if (_token) opts.headers['Authorization'] = `Bearer ${_token}`;
    return fetch(url, opts);
  }

  // ── Nav bar ─────────────────────────────────────────────────────────────────
  function _updateNav() {
    const nav = document.getElementById('authNav');
    if (!nav) return;
    if (_user) {
      const premium = _user.is_premium
        ? '<span class="nav-badge premium">✨ Premium</span>'
        : '<span class="nav-badge free">Free</span>';
      nav.innerHTML = `
        <a href="/profilo" class="nav-link">👤 ${_user.display_name}</a>
        ${premium}
        <button class="nav-btn" id="navLogout">Esci</button>`;
      document.getElementById('navLogout')?.addEventListener('click', logout);
    } else {
      nav.innerHTML = `<button class="nav-btn nav-btn--accent" id="navLogin">Accedi / Registrati</button>`;
      document.getElementById('navLogin')?.addEventListener('click', openModal);
    }
  }

  function _dispatchChange() {
    window.dispatchEvent(new CustomEvent('authchange', { detail: { user: _user } }));
  }

  // ── Modal ────────────────────────────────────────────────────────────────────
  let _modalEl = null;

  function _buildModal() {
    if (document.getElementById('authModal')) return;
    const el = document.createElement('div');
    el.id = 'authModal';
    el.className = 'modal hidden';
    el.innerHTML = `
      <div class="modal-backdrop" id="authBackdrop"></div>
      <div class="modal-box modal-box--sm">
        <button class="modal-close" id="authClose">✕</button>

        <div class="auth-tabs">
          <button class="auth-tab active" data-tab="login">Accedi</button>
          <button class="auth-tab" data-tab="register">Registrati</button>
        </div>

        <!-- Login -->
        <form id="loginForm" class="auth-form">
          <div class="field">
            <label>Email</label>
            <input type="email" id="loginEmail" placeholder="tua@email.it" required />
          </div>
          <div class="field">
            <label>Password</label>
            <input type="password" id="loginPw" placeholder="••••••••" required />
          </div>
          <p id="loginErr" class="auth-error hidden"></p>
          <button type="submit" class="btn-auth-submit">Accedi</button>
        </form>

        <!-- Register -->
        <form id="registerForm" class="auth-form hidden">
          <div class="field">
            <label>Nome visualizzato</label>
            <input type="text" id="regName" placeholder="es. Mamma di Sofia" required />
          </div>
          <div class="field">
            <label>Email</label>
            <input type="email" id="regEmail" placeholder="tua@email.it" required />
          </div>
          <div class="field">
            <label>Password</label>
            <input type="password" id="regPw" placeholder="Min. 6 caratteri" required minlength="6" />
          </div>
          <p id="regErr" class="auth-error hidden"></p>
          <button type="submit" class="btn-auth-submit">Crea account</button>
        </form>
      </div>`;
    document.body.appendChild(el);
    _modalEl = el;

    // Tabs
    el.querySelectorAll('.auth-tab').forEach(tab => {
      tab.addEventListener('click', () => {
        el.querySelectorAll('.auth-tab').forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        const isLogin = tab.dataset.tab === 'login';
        document.getElementById('loginForm').classList.toggle('hidden', !isLogin);
        document.getElementById('registerForm').classList.toggle('hidden', isLogin);
      });
    });

    // Close
    document.getElementById('authClose').addEventListener('click', closeModal);
    document.getElementById('authBackdrop').addEventListener('click', closeModal);

    // Login form
    document.getElementById('loginForm').addEventListener('submit', async e => {
      e.preventDefault();
      const err = document.getElementById('loginErr');
      err.classList.add('hidden');
      try {
        const res = await fetch('/auth/login', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: document.getElementById('loginEmail').value,
                                 password: document.getElementById('loginPw').value }),
        });
        if (!res.ok) { const d = await res.json(); throw new Error(d.detail || 'Errore'); }
        const { token, user } = await res.json();
        _save(token, user); closeModal(); _updateNav(); _dispatchChange();
      } catch (ex) { err.textContent = ex.message; err.classList.remove('hidden'); }
    });

    // Register form
    document.getElementById('registerForm').addEventListener('submit', async e => {
      e.preventDefault();
      const err = document.getElementById('regErr');
      err.classList.add('hidden');
      try {
        const res = await fetch('/auth/register', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: document.getElementById('regEmail').value,
                                 password: document.getElementById('regPw').value,
                                 display_name: document.getElementById('regName').value }),
        });
        if (!res.ok) { const d = await res.json(); throw new Error(d.detail || 'Errore'); }
        const { token, user } = await res.json();
        _save(token, user); closeModal(); _updateNav(); _dispatchChange();
      } catch (ex) { err.textContent = ex.message; err.classList.remove('hidden'); }
    });
  }

  function openModal() {
    _buildModal();
    document.getElementById('authModal').classList.remove('hidden');
    document.body.style.overflow = 'hidden';
  }

  function closeModal() {
    document.getElementById('authModal')?.classList.add('hidden');
    document.body.style.overflow = '';
  }

  // ── Public API ───────────────────────────────────────────────────────────────
  function init() {
    _updateNav();
    // Verify token is still valid
    if (_token) {
      fetch('/auth/me', { headers: { Authorization: `Bearer ${_token}` } })
        .then(r => { if (!r.ok) logout(); else r.json().then(u => { _user = u; localStorage.setItem(USER_KEY, JSON.stringify(u)); _updateNav(); _dispatchChange(); }); })
        .catch(() => {});
    }
  }

  return { init, get user() { return _user; }, get token() { return _token; },
           logout, openModal, closeModal, authFetch };
})();
