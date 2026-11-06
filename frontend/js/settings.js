(function () {
  const $ = (id) => document.getElementById(id);
  let prefs = [];

  async function loadSettings() {
    UI.loading($('settings'));
    try {
      const s = await API.get('/api/settings');
      const editable = App.can('SUPER_ADMIN');
      $('settingsNote').textContent = editable ? 'Changes apply immediately (the scheduler is reconfigured).' : 'Only SUPER_ADMIN can change system settings.';
      $('settings').innerHTML = s.settings.map((x) => `<div class="field"><label for="s_${UI.esc(x.setting_key)}"><code>${UI.esc(x.setting_key)}</code> - ${UI.esc(x.description || '')}</label>
        <input id="s_${UI.esc(x.setting_key)}" data-key="${UI.esc(x.setting_key)}" value="${UI.esc(x.setting_value)}" ${editable ? '' : 'disabled'}
          type="${x.value_type === 'INT' || x.value_type === 'FLOAT' ? 'number' : 'text'}" step="${x.value_type === 'FLOAT' ? 'any' : '1'}">
        <div class="err" data-err="${UI.esc(x.setting_key)}"></div></div>`).join('');
      const env = s.environment;
      $('env').innerHTML = `<dt>Oracle DSN</dt><dd><code>${UI.esc(env.oracle_dsn)}</code></dd>
        <dt>Gemini</dt><dd>${env.gemini_configured ? UI.badge('ACTIVE', 'configured') : UI.badge('PENDING', 'not configured - fallback mode')} <small>${UI.esc(env.gemini_model)}</small></dd>
        <dt>Email provider</dt><dd>${UI.esc(env.mail_provider)}</dd><dt>Max upload</dt><dd>${env.max_upload_mb} MB</dd>
        <dt>Demo mode</dt><dd>${env.demo_mode ? UI.badge('WARNING', 'ON') : 'off'}</dd>
        <dt>Fault injection</dt><dd>${env.fault_injection ? UI.badge('FAILED', env.fault_injection) : 'off'}</dd>
        <dt>Scheduler</dt><dd>${s.scheduler.running ? UI.badge('ACTIVE', 'running') : 'stopped'}</dd>`;
    } catch (e) { UI.errorBox($('settings'), e); }
  }

  async function loadPrefs() {
    try {
      const n = await API.get('/api/settings/notifications');
      prefs = n.preferences;
      $('provider').textContent = `Provider: ${n.provider}`;
      $('prefs').innerHTML = prefs.map((p, i) => `<div class="field"><label class="check"><input type="checkbox" data-i="${i}" ${p.email_enabled ? 'checked' : ''}>
        ${UI.esc(p.label)} <code class="muted">${UI.esc(p.event_type)}</code></label></div>`).join('');
      $('notifLog').innerHTML = UI.table([
        { key: 'sent_at', label: 'Time', render: (r) => UI.fmtDate(r.sent_at) }, { key: 'event_type', label: 'Event' },
        { key: 'recipient', label: 'Recipient' }, { key: 'subject', label: 'Subject', cls: 'wrap' },
        { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) }, { key: 'error_message', label: 'Error', cls: 'wrap' },
      ], n.recent, { empty: 'No notifications sent yet.' });
    } catch (e) { UI.errorBox($('prefs'), e); }
  }

  App.ready(() => {
    loadSettings();
    loadPrefs();
    $('saveSettings').onclick = (e) => UI.busy(e.currentTarget, async () => {
      document.querySelectorAll('[data-err]').forEach((el) => { el.textContent = ''; });
      const values = {};
      document.querySelectorAll('#settings input[data-key]').forEach((i) => { values[i.dataset.key] = i.value; });
      try {
        await API.put('/api/settings', { values });
        UI.toast('Settings saved', 'success');
        loadSettings();
      } catch (err) {
        Object.entries((err.detail && err.detail.fields) || {}).forEach(([k, m]) => {
          const el = document.querySelector(`[data-err="${CSS.escape(k)}"]`);
          if (el) el.textContent = m;
        });
        UI.error(err);
      }
    });
    $('savePrefs').onclick = (e) => UI.busy(e.currentTarget, async () => {
      const body = prefs.map((p, i) => ({ event_type: p.event_type, email_enabled: document.querySelector(`#prefs [data-i="${i}"]`).checked }));
      try { await API.put('/api/settings/notifications', { preferences: body }); UI.toast('Notification preferences saved', 'success'); } catch (err) { UI.error(err); }
    });
    $('testMail').onclick = (e) => UI.busy(e.currentTarget, async () => {
      try {
        const r = await API.post('/api/settings/notifications/test');
        UI.toast(r.status === 'SENT' ? 'Test email sent' : `Test email ${r.status}: ${r.error || ''}`, r.status === 'SENT' ? 'success' : 'warn', 8000);
        loadPrefs();
      } catch (err) { UI.error(err); }
    });
  });
})();
