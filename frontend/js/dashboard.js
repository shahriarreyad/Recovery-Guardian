(function () {
  const C = Charts.COLORS;
  const $ = (id) => document.getElementById(id);

  function kpi(label, value, sub, extra = '') {
    return `<div class="card kpi-card"><div class="label">${UI.esc(label)}</div>
      <div class="value">${value}</div><div class="sub">${sub || ''}</div>${extra}</div>`;
  }

  async function loadSummary() {
    UI.loading($('kpis'));
    try {
      const s = await API.get('/api/dashboard/summary');
      $('updatedAt').textContent = 'Updated ' + new Date().toLocaleTimeString();
      if (!s.database.connected) {
        $('dbError').innerHTML = `<div class="notice danger">Oracle is not reachable (${UI.esc(s.database.dsn)}): ${UI.esc(s.database.error)}.
          Start the database and check the .env settings.</div>`;
        $('kpis').innerHTML = '';
        return;
      }
      $('dbError').innerHTML = '';
      const b = s.backups;
      const last = s.last_successful_backup;
      $('kpis').innerHTML = [
        kpi('Database', '<span class="dot ok"></span> Online', UI.esc(s.database.server_version)),
        kpi('Total records', UI.fmtNum(s.total_records), `${Object.keys(s.table_counts).length} application tables`),
        kpi('Total backups', UI.fmtNum(b.total), `${UI.fmtNum(b.running)} running`),
        kpi('Successful', `<span style="color:var(--green)">${UI.fmtNum(b.success)}</span>`, `${UI.fmtNum(s.integrity.VERIFIED || 0)} verified`),
        kpi('Failed', `<span style="color:${b.failed ? 'var(--red)' : 'inherit'}">${UI.fmtNum(b.failed)}</span>`,
          `${UI.fmtNum((s.integrity.CORRUPTED || 0) + (s.integrity.MISSING || 0))} corrupted/missing`),
        kpi('Last successful backup', last ? `#${last.job_id}` : '—',
          last ? `${UI.fmtDate(last.started_at)} · ${UI.fmtNum(last.total_records)} rows` : 'No backup yet'),
        kpi('Open alerts', `<span style="color:${s.open_alert_count ? 'var(--amber)' : 'inherit'}">${UI.fmtNum(s.open_alert_count)}</span>`, 'Anomaly detection'),
        kpi('Imported rows', UI.fmtNum(s.imports.rows), `${UI.fmtNum(s.imports.count)} dataset import(s)`),
      ].join('');

      const counts = s.table_counts;
      Charts.draw('tableChart', {
        type: 'bar',
        data: { labels: Object.keys(counts), datasets: [{ label: 'Rows', data: Object.values(counts), backgroundColor: C.blue, borderRadius: 6 }] },
        options: { indexAxis: 'y', plugins: { legend: { display: false } } },
      });
      Charts.draw('backupChart', {
        type: 'doughnut',
        data: { labels: ['Success', 'Failed', 'Running'], datasets: [{ data: [b.success, b.failed, b.running], backgroundColor: [C.green, C.red, C.amber], borderWidth: 0 }] },
        options: { cutout: '65%', plugins: { legend: { position: 'bottom' } } },
      });

      $('alertList').innerHTML = s.active_alerts.length ? s.active_alerts.map((a) =>
        `<li><div><div>${UI.esc(a.title)}</div><small>${UI.fmtDate(a.detected_at)}</small></div>${UI.badge(a.severity)}</li>`).join('')
        : '<li class="muted">No open alerts.</li>';
      $('recoveryList').innerHTML = s.recent_recoveries.length ? s.recent_recoveries.map((r) =>
        `<li><div><div>Recovery #${r.recovery_id} ← backup #${r.source_job_id}</div>
          <small>${UI.fmtDate(r.started_at)} · ${UI.esc(r.requested_by)} · ${UI.fmtMs(r.duration_ms)}</small></div>${UI.badge(r.status)}</li>`).join('')
        : '<li class="muted">No recoveries performed yet.</li>';
    } catch (e) {
      UI.errorBox($('kpis'), e);
    }
  }

  async function loadActivity() {
    const days = Number($('days').value);
    try {
      const a = await API.get('/api/dashboard/activity?days=' + days);
      const labels = [];
      for (let i = days - 1; i >= 0; i--) {
        const d = new Date(); d.setDate(d.getDate() - i);
        labels.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`);
      }
      const series = (op) => labels.map((l) => (a.changes.find((c) => c.day === l && c.operation === op) || {}).n || 0);
      Charts.draw('activityChart', {
        type: 'line',
        data: {
          labels: labels.map((l) => l.slice(5)),
          datasets: [
            { label: 'Inserts', data: series('I'), borderColor: C.green, backgroundColor: 'rgba(16,185,129,.15)', fill: true, tension: .3 },
            { label: 'Updates', data: series('U'), borderColor: C.cyan, backgroundColor: 'rgba(34,211,238,.1)', fill: true, tension: .3 },
            { label: 'Deletes', data: series('D'), borderColor: C.red, backgroundColor: 'rgba(239,68,68,.12)', fill: true, tension: .3 },
          ],
        },
        options: { interaction: { mode: 'index', intersect: false }, scales: { y: { beginAtZero: true } } },
      });
    } catch (e) { UI.error(e, 'Activity'); }
  }

  App.ready(() => {
    loadSummary();
    loadActivity();
    $('refreshBtn').onclick = () => { loadSummary(); loadActivity(); };
    $('days').onchange = loadActivity;
    $('quickBackup').onclick = (ev) => UI.busy(ev.currentTarget, async () => {
      try {
        const r = await API.post('/api/backups', { label: 'Manual backup from dashboard' });
        UI.toast(`Backup #${r.job_id} created: ${UI.fmtNum(r.total_records)} records in ${UI.fmtMs(r.duration_ms)}`, 'success');
        loadSummary();
      } catch (e) { UI.error(e, 'Backup failed'); loadSummary(); }
    });
    setInterval(loadSummary, 60000);
  });
})();
