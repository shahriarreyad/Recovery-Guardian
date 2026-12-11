(function () {
  const form = document.getElementById('loginForm');
  const errBox = document.getElementById('loginError');
  const next = () => {
    const n = UI.param('next');
    return n && n.startsWith('/') && !n.startsWith('//') ? n : '/dashboard.html';
  };

  async function boot() {
    try {
      await API.get('/api/auth/me');
      location.href = next();
      return;
    } catch (e) { /* not logged in */ }
    try {
      const c = await API.get('/api/auth/csrf');
      API.setCsrf(c.csrf_token);
    } catch (e) {
      errBox.hidden = false;
      errBox.textContent = e.message;
    }
  }

  document.getElementById('useDemo').addEventListener('click', () => {
    document.getElementById('username').value = document.getElementById('demoUser').textContent.trim();
    document.getElementById('password').value = document.getElementById('demoPass').textContent.trim();
    document.getElementById('loginBtn').focus();
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    errBox.hidden = true;
    const username = document.getElementById('username').value.trim();
    const password = document.getElementById('password').value;
    if (!username || !password) {
      errBox.hidden = false;
      errBox.textContent = 'Enter your username and password.';
      return;
    }
    await UI.busy(document.getElementById('loginBtn'), async () => {
      try {
        await API.post('/api/auth/login', { username, password });
        location.href = next();
      } catch (err) {
        errBox.hidden = false;
        errBox.textContent = err.code === 'ACCOUNT_LOCKED'
          ? 'Account temporarily locked after repeated failed attempts. Try again later.'
          : err.message;
        if (err.code === 'CSRF_FAILED') boot();
      }
    });
  });
  boot();
})();
