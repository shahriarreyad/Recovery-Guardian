(function () {
  const $ = (id) => document.getElementById(id);
  const state = { page: 1 };
  const OP = { I: 'Insert', U: 'Update', D: 'Delete' };

  async function loadRules() {
    try {
      const r = await API.get('/api/anomaly/rules');
      const t = r.thresholds;
      const detail = {
        MASS_DELETE: `≥ max(${t['anomaly.mass_delete.min_rows']} rows, ${t['anomaly.mass_delete.pct']}% of table) in ${t['anomaly.window_minutes']} min`,
        MASS_UPDATE: `≥ max(${t['anomaly.mass_update.min_rows']} rows, ${t['anomaly.mass_update.pct']}% of table) in ${t['anomaly.window_minutes']} min`,
        FAILED_LOGIN: `≥ ${t['anomaly.failed_login.threshold']} failures in ${t['anomaly.failed_login.window_minutes']} min`,
        BACKUP_FAIL_STREAK: `${t['anomaly.backup_fail.streak']} consecutive failed backups`,
        STALE_BACKUP: `no successful backup for ${t['anomaly.stale_backup.hours']} h`,
        CHANGE_SPIKE: `hourly changes > mean + ${t['anomaly.spike.sigma']}σ (min ${t['anomaly.spike.min_changes']})`,
      };
      $('rules').innerHTML = r.rules.map((rule) => `<div class="card" style="background:var(--bg-2)">
        <div class="card-head"><h3>${UI.esc(rule.code)}</h3>${UI.badge(rule.severity)}</div>
        <div class="muted">${UI.esc(rule.description)}</div><div class="section"><code>${UI.esc(detail[rule.code] || '')}</code></div></div>`).join('');
    } catch (e) { UI.errorBox($('rules'), e); }
  }

  async function loadAlerts() {
    UI.loading($('alerts'));
    try {
      const res = await API.get('/api/alerts' + API.qs({ status: $('fStatus').value, severity: $('fSeverity').value, page: state.page }));
      $('alerts').innerHTML = UI.table([
        { key: 'alert_id', label: 'ID', render: (r) => '#' + r.alert_id },
        { key: 'severity', label: 'Severity', render: (r) => UI.badge(r.severity) },
        { key: 'rule_code', label: 'Rule' },
        { key: 'title', label: 'Title', cls: 'wrap', render: (r) => `${UI.esc(r.title)}<div class="muted" style="font-size:.78rem">${UI.esc(r.message || '')}</div>` },
        { key: 'metric_value', label: 'Observed / threshold', cls: 'num', render: (r) => r.metric_value === null ? '-' : `${UI.fmtNum(r.metric_value)} / ${UI.fmtNum(r.threshold_value)}` },
        { key: 'detected_at', label: 'Detected', render: (r) => UI.fmtDate(r.detected_at) },
        { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) + (r.email_sent === 'Y' ? ' <span class="badge info">emailed</span>' : '') },
        { key: '_a', label: '', render: (r) => (App.can('DBA') && r.status !== 'RESOLVED' ? `<span class="actions">
            ${r.status === 'OPEN' ? `<button class="btn sm" data-ack="${r.alert_id}">Acknowledge</button>` : ''}
            <button class="btn sm cyan" data-res="${r.alert_id}">Resolve</button></span>` : '') },
      ], res.rows, { empty: 'No alerts match the filter.' });
      $('alerts').querySelectorAll('[data-ack]').forEach((b) => b.onclick = () => act(b, `/api/alerts/${b.dataset.ack}/acknowledge`));
      $('alerts').querySelectorAll('[data-res]').forEach((b) => b.onclick = () => act(b, `/api/alerts/${b.dataset.res}/resolve`));
      UI.pager($('pager'), res, (p) => { state.page = p; loadAlerts(); });
    } catch (e) { UI.errorBox($('alerts'), e); }
  }

  async function act(btn, url) {
    await UI.busy(btn, async () => {
      try { await API.post(url); UI.toast('Alert updated', 'success'); loadAlerts(); } catch (e) { UI.error(e); }
    });
  }

  async function loadStats() {
    try {
      const s = await API.get('/api/anomaly/stats');
      $('changes').innerHTML = UI.table([{ key: 'table_name', label: 'Table' }, { key: 'operation', label: 'Operation', render: (r) => OP[r.operation] },
        { key: 'n', label: 'Rows', cls: 'num', render: (r) => UI.fmtNum(r.n) }], s.changes_24h, { empty: 'No logged changes in the last 24 hours.' });
    } catch (e) { UI.errorBox($('changes'), e); }
  }

  async function simulate(btn, payload, warning) {
    const ok = await UI.confirm({ title: 'Run incident simulation?', message: warning, danger: true, confirmLabel: 'Run' });
    if (!ok) return;
    await UI.busy(btn, async () => {
      try {
        const r = await API.post('/api/demo/simulate', payload);
        UI.toast(`${r.action}: ${r.rows_affected !== undefined ? r.rows_affected + ' rows affected. ' : ''}${r.hint || ''}`, 'warn', 8000);
        loadStats();
      } catch (e) { UI.error(e); }
    });
  }

  App.ready(async () => {
    loadRules(); loadAlerts(); loadStats();
    $('fStatus').onchange = $('fSeverity').onchange = () => { state.page = 1; loadAlerts(); };
    $('reloadBtn').onclick = () => { loadAlerts(); loadStats(); };
    $('scanBtn').onclick = (e) => UI.busy(e.currentTarget, async () => {
      try {
        const r = await API.post('/api/anomaly/scan');
        UI.toast(r.created.length ? `${r.created.length} new alert(s) raised` : 'Scan complete: no new anomalies', r.created.length ? 'warn' : 'success');
        loadAlerts(); loadStats();
      } catch (err) { UI.error(err); }
    });
    if (App.can('SUPER_ADMIN')) {
      try {
        const d = await API.get('/api/demo/status');
        if (d.demo_mode) {
          $('demoCard').hidden = false;
          $('dDelete').onclick = (e) => simulate(e.currentTarget, { action: 'mass_delete', table: $('dTable').value, count: Number($('dCount').value) },
            `This deletes ${$('dCount').value} random rows from ${$('dTable').value}.`);
          $('dUpdate').onclick = (e) => simulate(e.currentTarget, { action: 'mass_update', count: Number($('dCount').value) },
            `This sets ${$('dCount').value} random payments to REFUNDED.`);
          $('dCorrupt').onclick = (e) => simulate(e.currentTarget, { action: 'corrupt_backup', backup_id: Number($('dBackup').value) },
            'This flips one byte inside the backup file so that verification fails.');
        }
      } catch (e) { /* demo panel stays hidden */ }
    }
    setInterval(loadAlerts, 30000);
  });
})();
