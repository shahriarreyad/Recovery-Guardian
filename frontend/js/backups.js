(function () {
  const $ = (id) => document.getElementById(id);
  const state = { page: 1, size: 25, status: '' };

  async function load() {
    UI.loading($('list'));
    try {
      const res = await API.get('/api/backups' + API.qs({ page: state.page, size: state.size, status: state.status }));
      const s = res.stats || {};
      $('stats').innerHTML = [['Total backups', s.total], ['Successful', s.success], ['Failed', s.failed]].map(([l, v]) =>
        `<div class="card kpi-card"><div class="label">${l}</div><div class="value">${UI.fmtNum(v || 0)}</div></div>`).join('');
      const cols = [
        { key: 'job_id', label: 'ID', render: (r) => `#${r.job_id}` },
        { key: 'backup_type', label: 'Type', render: (r) => UI.badge(r.backup_type) },
        { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) },
        { key: 'label', label: 'Label', cls: 'wrap', render: (r) => UI.esc(r.label || '') + (r.error_message ? `<div class="diff-minus" style="font-size:.78rem">${UI.esc(r.error_message)}</div>` : '') },
        { key: 'started_at', label: 'Started', render: (r) => UI.fmtDate(r.started_at) },
        { key: 'duration_ms', label: 'Duration', cls: 'num', render: (r) => UI.fmtMs(r.duration_ms) },
        { key: 'total_records', label: 'Records', cls: 'num', render: (r) => UI.fmtNum(r.total_records) },
        { key: 'file_size_bytes', label: 'Size', cls: 'num', render: (r) => UI.fmtBytes(r.file_size_bytes) },
        { key: 'integrity_status', label: 'Integrity', render: (r) => UI.badge(r.integrity_status) },
        { key: 'triggered_by', label: 'By', render: (r) => UI.esc(r.triggered_by || 'scheduler') },
        {
          key: '_a', label: 'Actions', render: (r) => `<span class="actions">
            <button class="btn sm" data-detail="${r.job_id}">Details</button>
            ${r.status === 'SUCCESS' && App.can('DBA') ? `<button class="btn sm cyan" data-verify="${r.job_id}">Verify</button>
              <a class="btn sm" href="/recovery-preview.html?backup_id=${r.job_id}">Restore…</a>` : ''}
            ${r.status === 'SUCCESS' && App.can('SUPER_ADMIN') ? `<a class="btn sm" href="/api/backups/${r.job_id}/download">Download</a>` : ''}
          </span>`,
        },
      ];
      $('list').innerHTML = UI.table(cols, res.rows, { empty: 'No backups yet. Create the first one above.' });
      $('list').querySelectorAll('[data-detail]').forEach((b) => b.onclick = () => details(b.dataset.detail));
      $('list').querySelectorAll('[data-verify]').forEach((b) => b.onclick = () => UI.busy(b, () => verify(b.dataset.verify)));
      UI.pager($('pager'), res, (p) => { state.page = p; load(); });
    } catch (e) { UI.errorBox($('list'), e); }
  }

  async function details(id) {
    try {
      const b = await API.get(`/api/backups/${id}`);
      UI.modal({
        title: `Backup #${b.job_id}`, wide: true,
        body: `<dl class="kv">
          <dt>Type</dt><dd>${UI.badge(b.backup_type)}</dd><dt>Status</dt><dd>${UI.badge(b.status)}</dd>
          <dt>Label</dt><dd>${UI.esc(b.label || '-')}</dd><dt>Started</dt><dd>${UI.fmtDate(b.started_at)}</dd>
          <dt>Finished</dt><dd>${UI.fmtDate(b.finished_at)}</dd><dt>Duration</dt><dd>${UI.fmtMs(b.duration_ms)}</dd>
          <dt>File</dt><dd><code>${UI.esc(b.file_name || '-')}</code></dd><dt>Size</dt><dd>${UI.fmtBytes(b.file_size_bytes)}</dd>
          <dt>SHA-256</dt><dd><code>${UI.esc(b.sha256 || '-')}</code></dd>
          <dt>Integrity</dt><dd>${UI.badge(b.integrity_status)} <small>last verified ${UI.fmtDate(b.last_verified_at)}</small></dd>
          <dt>Schema version</dt><dd>${UI.esc(b.schema_version || '-')}</dd>
          ${b.error_message ? `<dt>Error</dt><dd class="diff-minus">${UI.esc(b.error_message)}</dd>` : ''}
        </dl><h3 class="section">Tables in this snapshot</h3>
        ${UI.table([{ key: 'table_name', label: 'Table' }, { key: 'row_count', label: 'Rows', cls: 'num', render: (r) => UI.fmtNum(r.row_count) },
          { key: 'table_checksum', label: 'Table checksum', render: (r) => UI.shortHash(r.table_checksum) }], b.tables, { empty: 'No tables (failed backup).' })}`,
      });
    } catch (e) { UI.error(e); }
  }

  async function verify(id) {
    try {
      const r = await API.post(`/api/backups/${id}/verify`);
      UI.toast(`Backup #${id}: ${r.integrity_status} - ${r.message}`, r.integrity_status === 'VERIFIED' ? 'success' : 'error', 7000);
      load();
    } catch (e) { UI.error(e); }
  }

  async function loadSchedule() {
    try {
      const s = await API.get('/api/backups/schedule');
      $('interval').value = s.interval_minutes;
      $('verifyInterval').value = s.verify_interval_minutes;
      $('schedStatus').innerHTML = UI.badge(s.scheduler.running ? 'ACTIVE' : 'N', s.scheduler.running ? 'Scheduler running' : 'Scheduler off');
      $('nextRuns').innerHTML = s.scheduler.jobs.length ? s.scheduler.jobs.map((j) =>
        `${UI.esc(j.id)}: next run ${UI.fmtDate(j.next_run)}`).join('<br>') : 'No scheduled jobs.';
    } catch (e) { UI.error(e, 'Schedule'); }
  }

  App.ready(() => {
    load();
    loadSchedule();
    $('reloadBtn').onclick = load;
    $('statusFilter').onchange = () => { state.status = $('statusFilter').value; state.page = 1; load(); };
    $('createBtn').onclick = (e) => UI.busy(e.currentTarget, async () => {
      try {
        const r = await API.post('/api/backups', { label: $('label').value.trim() });
        UI.toast(`Backup #${r.job_id} created: ${UI.fmtNum(r.total_records)} records, ${UI.fmtBytes(r.file_size_bytes)}, ${UI.fmtMs(r.duration_ms)}`, 'success', 7000);
        $('label').value = '';
      } catch (err) { UI.error(err, 'Backup failed'); }
      load();
    });
    $('verifyAllBtn').onclick = (e) => UI.busy(e.currentTarget, async () => {
      try {
        const r = await API.post('/api/backups/verify-all');
        const summary = Object.entries(r.summary).map(([k, v]) => `${k}: ${v}`).join(', ') || 'nothing to verify';
        UI.toast(`Verified ${r.checked} backup(s) - ${summary}`, r.summary.CORRUPTED || r.summary.MISSING ? 'error' : 'success', 8000);
        load();
      } catch (err) { UI.error(err); }
    });
    $('saveSched').onclick = (e) => UI.busy(e.currentTarget, async () => {
      try {
        await API.put('/api/backups/schedule', { interval_minutes: Number($('interval').value), verify_interval_minutes: Number($('verifyInterval').value) });
        UI.toast('Schedule saved', 'success');
        loadSchedule();
      } catch (err) { UI.error(err); }
    });
  });
})();
