(function () {
  const $ = (id) => document.getElementById(id);
  let preview = null;
  let countdown = null;

  async function loadBackups() {
    try {
      const rows = await API.get('/api/backups/successful');
      const wanted = UI.param('backup_id');
      $('backupSel').innerHTML = rows.length ? rows.map((b) =>
        `<option value="${b.job_id}" ${String(b.job_id) === wanted ? 'selected' : ''}>#${b.job_id} · ${UI.fmtDate(b.started_at)} · ${b.backup_type} · ${UI.fmtNum(b.total_records)} rows · ${b.integrity_status}</option>`).join('')
        : '<option value="">No successful backups yet</option>';
      if (wanted && rows.some((b) => String(b.job_id) === wanted)) generate();
    } catch (e) { UI.error(e); }
  }

  function rowsTable(rows, kind) {
    if (!rows.length) return '<div class="empty">No rows of this kind.</div>';
    const data = kind === 'update' ? rows.map((r) => r.after) : rows;
    const keys = Object.keys(data[0]).filter((k) => !['CREATED_AT', 'UPDATED_AT', 'EXTRA_ATTRIBUTES'].includes(k));
    if (kind !== 'update') return UI.table(keys.map((k) => ({ key: k, label: k })), data);
    return UI.table([{ key: 'k', label: 'Changed columns', cls: 'wrap', render: (r) => {
      const changed = keys.filter((k) => String(r.before[k]) !== String(r.after[k]));
      return changed.map((k) => `<b>${UI.esc(k)}</b>: <span class="diff-minus">${UI.esc(r.before[k])}</span> → <span class="diff-plus">${UI.esc(r.after[k])}</span>`).join('<br>');
    } }, { key: 'pk', label: 'Row', render: (r) => UI.esc(r.after[keys[0]]) }], rows);
  }

  function renderPreview(p) {
    const totals = p.changes.reduce((a, c) => ({ i: a.i + c.to_insert, d: a.d + c.to_delete, u: a.u + c.to_update }), { i: 0, d: 0, u: 0 });
    $('previewArea').innerHTML = `<div class="card">
      <div class="card-head"><h2>2 · Preview for Backup #${p.backup_id}</h2>
        <span>${UI.badge('VERIFIED', 'Integrity verified')} <span class="badge info" id="expiry"></span></span></div>
      <p class="muted">Snapshot taken ${UI.fmtDate(p.backup_started_at)}. Restoring will
        <span class="diff-plus">re-insert ${UI.fmtNum(totals.i)}</span>,
        <span class="diff-minus">delete ${UI.fmtNum(totals.d)}</span> and
        <span class="diff-change">revert ${UI.fmtNum(totals.u)}</span> row(s).</p>
      ${p.warnings.length ? `<div class="notice warn"><b>Before you restore:</b><ul>${p.warnings.map((w) => `<li>${UI.esc(w)}</li>`).join('')}</ul></div>` : ''}
      <div class="section">${UI.table([
        { key: 'table', label: 'Table' },
        { key: 'backup_rows', label: 'Rows in snapshot', cls: 'num', render: (r) => UI.fmtNum(r.backup_rows) },
        { key: 'live_rows', label: 'Rows now', cls: 'num', render: (r) => UI.fmtNum(r.live_rows) },
        { key: 'to_insert', label: '+ Re-insert', cls: 'num', render: (r) => `<span class="${r.to_insert ? 'diff-plus' : 'muted'}">${UI.fmtNum(r.to_insert)}</span>` },
        { key: 'to_delete', label: '− Delete', cls: 'num', render: (r) => `<span class="${r.to_delete ? 'diff-minus' : 'muted'}">${UI.fmtNum(r.to_delete)}</span>` },
        { key: 'to_update', label: '~ Revert', cls: 'num', render: (r) => `<span class="${r.to_update ? 'diff-change' : 'muted'}">${UI.fmtNum(r.to_update)}</span>` },
      ], p.changes)}</div>
      <h3 class="section">Affected records (sample)</h3>
      <div class="inline"><div class="field"><label>Table</label><select id="sampleTable">${p.changes.map((c) => `<option>${c.table}</option>`).join('')}</select></div>
        <div class="field"><label>Kind</label><select id="sampleKind"><option value="insert">Will be re-inserted</option><option value="delete">Will be deleted</option><option value="update">Will be reverted</option></select></div>
        <button class="btn" id="sampleBtn">Show</button></div>
      <div id="samples" class="section"></div>
      <h2 class="section">3 · Confirm restoration</h2>
      <p class="muted">You will be asked to type <code>${UI.esc(p.confirm_text_required)}</code> and re-enter your password.
        If the data changes after this preview, the restore is refused and you must generate a new preview.</p>
      <div class="actions"><button class="btn danger solid" id="restoreBtn">↺ Restore Backup #${p.backup_id}…</button>
        <button class="btn" id="cancelBtn">Cancel preview</button></div>
      <div id="result" class="section"></div></div>`;
    const pick = p.changes.find((c) => c.to_insert || c.to_delete || c.to_update);
    if (pick) {
      $('sampleTable').value = pick.table;
      $('sampleKind').value = pick.to_insert ? 'insert' : pick.to_delete ? 'delete' : 'update';
    }
    $('sampleBtn').onclick = loadSamples;
    $('restoreBtn').onclick = restore;
    $('cancelBtn').onclick = cancel;
    loadSamples();
    startCountdown(p.expires_at);
  }

  function startCountdown(expires) {
    clearInterval(countdown);
    const end = new Date(expires).getTime();
    const tick = () => {
      const el = $('expiry');
      if (!el) return clearInterval(countdown);
      const left = Math.max(0, Math.round((end - Date.now()) / 1000));
      el.textContent = left ? `Preview valid ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` : 'Preview expired';
      if (!left) { clearInterval(countdown); const b = $('restoreBtn'); if (b) b.disabled = true; }
    };
    tick();
    countdown = setInterval(tick, 1000);
  }

  async function loadSamples() {
    UI.loading($('samples'));
    try {
      const r = await API.get(`/api/recovery/preview/${preview.recovery_id}/rows` + API.qs({ table: $('sampleTable').value, kind: $('sampleKind').value }));
      $('samples').innerHTML = rowsTable(r.rows, r.kind) + `<p class="muted">Showing up to ${r.limit} rows.</p>`;
    } catch (e) { UI.errorBox($('samples'), e); }
  }

  async function generate() {
    const id = $('backupSel').value;
    if (!id) { UI.toast('Choose a backup first', 'warn'); return; }
    await UI.busy($('previewBtn'), async () => {
      UI.loading($('previewArea'), 'Verifying checksum and comparing snapshot with live data…');
      try {
        preview = await API.post('/api/recovery/preview', { backup_id: Number(id) });
        renderPreview(preview);
      } catch (e) {
        $('previewArea').innerHTML = `<div class="notice danger"><b>Preview refused:</b> ${UI.esc(e.message)}</div>`;
      }
    });
  }

  async function restore() {
    const c = await UI.confirm({
      title: `Restore Backup #${preview.backup_id}?`, danger: true, confirmLabel: 'Restore now',
      message: 'All seven university tables will be replaced by this snapshot in one transaction. A safety backup is taken first.',
      requireText: preview.confirm_text_required, requirePassword: true,
    });
    if (!c) return;
    await UI.busy($('restoreBtn'), async () => {
      UI.loading($('result'), 'Restoring… (safety backup, lock, delete, insert, verify)');
      try {
        const r = await API.post('/api/recovery/execute', { recovery_id: preview.recovery_id, confirm_token: preview.confirm_token,
          confirm_text: c.text, password: c.password });
        clearInterval(countdown);
        $('restoreBtn').disabled = true;
        $('result').innerHTML = `<div class="notice"><b>Recovery #${r.recovery_id} completed.</b>
          Deleted ${UI.fmtNum(r.rows_deleted)} and inserted ${UI.fmtNum(r.rows_inserted)} rows in ${UI.fmtMs(r.duration_ms)}.
          Checksums: ${r.verification.checksums_match ? 'match' : 'MISMATCH'} · Orphan rows: ${r.verification.orphans}
          · Referential integrity ${UI.badge(r.verification.status)} · Safety backup #${r.safety_backup_id}.
          <div class="actions section"><button class="btn sm" id="viewLog">View step log</button></div></div>`;
        $('viewLog').onclick = () => showJob(r.recovery_id);
        UI.toast('Recovery completed and verified', 'success');
        loadJobs();
      } catch (e) {
        const rid = e.detail && e.detail.recovery_id;
        $('result').innerHTML = `<div class="notice danger"><b>Restore failed:</b> ${UI.esc(e.message)}
          ${rid ? `<div class="actions section"><button class="btn sm" id="viewLog">View step log</button></div>` : ''}</div>`;
        if (rid) $('viewLog').onclick = () => showJob(rid);
        loadJobs();
      }
    });
  }

  async function cancel() {
    try {
      await API.post(`/api/recovery/${preview.recovery_id}/cancel`);
      clearInterval(countdown);
      $('previewArea').innerHTML = '<div class="empty">Preview cancelled.</div>';
      loadJobs();
    } catch (e) { UI.error(e); }
  }

  async function showJob(id) {
    try {
      const j = await API.get(`/api/recovery/jobs/${id}`);
      UI.modal({
        title: `Recovery #${j.recovery_id} · ${j.status}`, wide: true,
        body: `<dl class="kv"><dt>From backup</dt><dd>#${j.source_job_id}</dd><dt>Safety backup</dt><dd>${j.safety_backup_job_id ? '#' + j.safety_backup_job_id : '-'}</dd>
          <dt>Requested by</dt><dd>${UI.esc(j.requested_by)}</dd><dt>Duration</dt><dd>${UI.fmtMs(j.duration_ms)}</dd>
          <dt>Verification</dt><dd>${UI.badge(j.verification_status)}</dd>${j.error_message ? `<dt>Error</dt><dd class="diff-minus">${UI.esc(j.error_message)}</dd>` : ''}</dl>
          <h3 class="section">Steps</h3>${UI.table([{ key: 'step_no', label: '#' }, { key: 'step_name', label: 'Step' }, { key: 'table_name', label: 'Table' },
            { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) }, { key: 'rows_affected', label: 'Rows', cls: 'num', render: (r) => UI.fmtNum(r.rows_affected) },
            { key: 'message', label: 'Message', cls: 'wrap' }, { key: 'logged_at', label: 'Time', render: (r) => UI.fmtDate(r.logged_at) }], j.logs, { empty: 'No steps logged (preview only).' })}`,
      });
    } catch (e) { UI.error(e); }
  }

  async function loadJobs() {
    try {
      const rows = await API.get('/api/recovery/jobs');
      $('jobs').innerHTML = UI.table([
        { key: 'recovery_id', label: 'ID', render: (r) => '#' + r.recovery_id },
        { key: 'source_job_id', label: 'From backup', render: (r) => '#' + r.source_job_id },
        { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) },
        { key: 'verification_status', label: 'Verification', render: (r) => UI.badge(r.verification_status) },
        { key: 'rows_inserted', label: 'Inserted', cls: 'num', render: (r) => UI.fmtNum(r.rows_inserted) },
        { key: 'rows_deleted', label: 'Deleted', cls: 'num', render: (r) => UI.fmtNum(r.rows_deleted) },
        { key: 'duration_ms', label: 'Duration', cls: 'num', render: (r) => UI.fmtMs(r.duration_ms) },
        { key: 'requested_by', label: 'By' },
        { key: 'created_at', label: 'Created', render: (r) => UI.fmtDate(r.created_at) },
        { key: '_a', label: '', render: (r) => `<button class="btn sm" data-job="${r.recovery_id}">Details</button>` },
      ], rows, { empty: 'No recovery jobs yet.' });
      $('jobs').querySelectorAll('[data-job]').forEach((b) => b.onclick = () => showJob(b.dataset.job));
    } catch (e) { UI.errorBox($('jobs'), e); }
  }

  App.ready(() => {
    loadJobs();
    $('reloadJobs').onclick = loadJobs;
    if (App.can('DBA')) {
      loadBackups();
      $('previewBtn').onclick = generate;
    } else {
      $('previewArea').innerHTML = '<div class="notice">Your role (VIEWER) can view recovery history but cannot restore.</div>';
    }
  });
})();
