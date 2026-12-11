/* Builds the sidebar + topbar, loads the current user, then runs page code via App.ready(). */
(function () {
  const NAV = [
    ['Overview', [['dashboard', 'Dashboard', '◧'], ['explorer', 'Database Explorer', '▦'], ['dataset-management', 'Dataset Management', '⇪']]],
    ['Backup & Recovery', [['backups', 'Backup Management', '⛁'], ['timeline', 'Recovery Timeline', '⟟'],
      ['recovery-preview', 'Recovery Preview', '↺']]],
    ['Intelligence', [['assistant', 'AI Recovery Assistant', '✦'], ['anomalies', 'Anomaly Detection', '⚠']]],
    ['Administration', [['audit', 'Audit Logs', '☰'], ['settings', 'Settings', '⚙']]],
  ];
  const ROLE_LEVEL = { VIEWER: 1, DBA: 2, SUPER_ADMIN: 3 };
  const readyFns = [];

  const App = {
    user: null,
    ready(fn) { if (App.user) fn(App.user); else readyFns.push(fn); },
    can(role) { return App.user && ROLE_LEVEL[App.user.role] >= ROLE_LEVEL[role]; },
  };
  window.App = App;

  function render() {
    const page = document.body.dataset.page;
    const sidebar = document.getElementById('sidebar');
    sidebar.innerHTML = `<div class="brand"><div class="brand-logo">RG</div>
      <div class="brand-name">Recovery Guardian<small>Oracle AI · Backup & Recovery</small></div></div>
      ${NAV.map(([group, items]) => `<div class="nav-group">${group}</div><nav class="nav">${items.map(([id, label, ico]) =>
        `<a href="/${id}.html" class="${id === page ? 'active' : ''}" title="${label}" aria-label="${label}"><span class="ico" aria-hidden="true">${ico}</span>${label}</a>`).join('')}</nav>`).join('')}`;

    const top = document.getElementById('topbar');
    top.innerHTML = `<button class="btn ghost menu-btn" id="menuBtn" aria-label="Menu">☰</button>
      <div class="title"><h1>${UI.esc(document.body.dataset.title || '')}</h1><p>${UI.esc(document.body.dataset.subtitle || '')}</p></div>
      <span class="badge neutral" id="dbStatus"><span class="dot"></span> Oracle</span>
      <div class="user-chip"><div class="avatar" id="avatar">?</div><div class="who"><div id="uname">…</div><small id="urole"></small></div></div>
      <button class="btn sm" id="logoutBtn">Log out</button>`;
    document.getElementById('menuBtn').onclick = () => sidebar.classList.toggle('open');
    document.getElementById('logoutBtn').onclick = async () => {
      try { await API.post('/api/auth/logout'); } catch (e) { /* ignore */ }
      location.href = '/index.html';
    };
  }

  async function checkDb() {
    const el = document.getElementById('dbStatus');
    try {
      const h = await API.get('/api/health/db');
      el.innerHTML = `<span class="dot ${h.connected ? 'ok' : 'bad'}"></span> Oracle ${h.connected ? 'connected' : 'offline'}`;
      el.title = h.connected ? `Server ${h.server_version} · ${h.dsn}` : (h.error || '');
    } catch (e) {
      el.innerHTML = '<span class="dot bad"></span> Oracle unknown';
    }
  }

  async function init() {
    render();
    try {
      const me = await API.get('/api/auth/me');
      API.setCsrf(me.csrf_token);
      App.user = me;
      document.getElementById('uname').textContent = me.username;
      document.getElementById('urole').textContent = me.role;
      document.getElementById('avatar').textContent = me.username.slice(0, 1).toUpperCase();
      document.querySelectorAll('[data-role]').forEach((el) => { if (!App.can(el.dataset.role)) el.hidden = true; });
      checkDb();
      setInterval(checkDb, 60000);
      readyFns.splice(0).forEach((fn) => {
        try { fn(me); } catch (e) { console.error(e); UI.error(e); }
      });
    } catch (e) {
      if (e.status !== 401) UI.error(e, 'Could not load session');
      if (e.status === 401) location.href = '/index.html?next=' + encodeURIComponent(location.pathname);
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();
