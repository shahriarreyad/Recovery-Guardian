(function () {
  const $ = (id) => document.getElementById(id);
  const TRANSFORMS = ['NONE', 'TRIM', 'UPPER', 'LOWER', 'LOOKUP_DEPT', 'GENDER_CODE', 'TO_JSON_EXTRA'];
  const W = { fileId: null, preview: null, imp: null, targets: [] };
  const histState = { page: 1 };

  /* ---------------- wizard navigation ---------------- */
  function step(n) {
    document.querySelectorAll('[data-wstep]').forEach((el) => { el.hidden = Number(el.dataset.wstep) !== n; });
    document.querySelectorAll('.step').forEach((el) => {
      const s = Number(el.dataset.step);
      el.classList.toggle('active', s === n);
      el.classList.toggle('done', s < n);
    });
  }

  /* ---------------- step 1: upload ---------------- */
  async function upload() {
    const f = $('file').files[0];
    if (!f) { UI.toast('Choose a .csv or .xlsx file first', 'warn'); return; }
    const ext = f.name.split('.').pop().toLowerCase();
    if (!['csv', 'xlsx'].includes(ext)) { UI.toast('Only .csv and .xlsx files are accepted', 'error'); return; }
    const fd = new FormData();
    fd.append('file', f);
    fd.append('source_name', $('sourceName').value.trim());
    if ($('sheet').value.trim()) fd.append('sheet', $('sheet').value.trim());
    await UI.busy($('uploadBtn'), async () => {
      try {
        const r = await API.upload('/api/datasets/upload', fd);
        UI.toast(`Uploaded ${r.file.original_filename}: ${UI.fmtNum(r.profile.total_rows)} rows`, 'success');
        showPreview(r);
      } catch (e) {
        if (e.code === 'DUPLICATE_FILE' && e.detail.file_id) {
          UI.toast(e.message + ' Opening the existing upload.', 'warn', 7000);
          openFile(e.detail.file_id);
        } else UI.error(e, 'Upload rejected');
      }
    });
  }

  /* ---------------- step 2: preview ---------------- */
  async function openFile(fileId) {
    switchTab('wizard');
    try { showPreview(await API.get(`/api/datasets/${fileId}/preview`)); } catch (e) { UI.error(e); }
  }

  function showPreview(r) {
    W.fileId = r.file.file_id;
    W.preview = r;
    const p = r.profile;
    const missingTotal = p.columns.reduce((a, c) => a + c.missing, 0);
    $('pvTitle').textContent = `Preview · ${r.file.original_filename}`;
    $('pvStats').innerHTML = `<div class="stat-row">
      ${[['File size', UI.fmtBytes(r.file.file_size_bytes)], ['Type', r.file.detected_type + (r.file.encoding ? ' · ' + r.file.encoding : '')],
        ['Total rows', UI.fmtNum(p.total_rows)], ['Total columns', p.total_columns], ['Missing values', UI.fmtNum(missingTotal)],
        ['Duplicate rows', UI.fmtNum(p.duplicate_rows)]].map(([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${UI.esc(v)}</div></div>`).join('')}
      </div><p class="muted">SHA-256 <code>${UI.esc(r.file.sha256)}</code>${r.file.source_name ? ' · Source: ' + UI.esc(r.file.source_name) : ''}</p>`;
    $('pvWarnings').innerHTML = p.warnings.length || p.duplicate_rows
      ? `<div class="notice warn"><ul>${p.warnings.map((w) => `<li>${UI.esc(w)}</li>`).join('')}
        ${p.duplicate_rows ? `<li>${p.duplicate_rows} fully duplicated row(s) found - they will be reported during validation.</li>` : ''}</ul></div>` : '';
    $('pvColumns').innerHTML = UI.table([
      { key: 'name', label: 'Column' },
      { key: 'inferred_type', label: 'Detected type', render: (c) => `${UI.esc(c.inferred_type)} <small>(${Math.round(c.type_confidence * 100)}%)</small>` },
      { key: 'missing', label: 'Missing', cls: 'num', render: (c) => `${UI.fmtNum(c.missing)} <small>(${c.missing_pct}%)</small>` },
      { key: 'unique', label: 'Unique', cls: 'num', render: (c) => UI.fmtNum(c.unique) },
      { key: 'sample', label: 'Sample values', cls: 'wrap', render: (c) => c.sample.map((s) => `<code>${UI.esc(s)}</code>`).join(' ') },
    ], p.columns);
    // file column order (JSON object keys arrive sorted, so use the profile's column list)
    const cols = p.columns.map((c) => c.name);
    $('pvRows').innerHTML = UI.table(cols.map((c) => ({ key: c, label: c })), p.first_rows);
    renderTargetFit(r.target_fit || []);
    step(2);
  }

  /* Target table recommendation: scores every Oracle table against the file's columns. */
  function renderTargetFit(fit) {
    W.fit = fit;
    const best = fit.find((f) => f.recommended);
    if (best && $('target').querySelector(`option[value="${best.table}"]`)) $('target').value = best.table;
    $('targetFit').innerHTML = fit.length ? (best
      ? `<div class="notice">Recommended target: <b>${UI.esc(best.label)}</b> (<code>${best.table}</code>) · ${UI.esc(best.reason)}.</div>`
      : '<div class="notice warn">No Oracle table has all of its required columns in this file. Check the file, or choose a table and map the columns manually.</div>')
      + UI.table([
        { key: 'table', label: 'Oracle table', render: (f) => `<b>${UI.esc(f.label)}</b> <small class="muted">${f.table}</small>${f.recommended ? ' ' + UI.badge('OK', 'recommended') : ''}` },
        { key: 'matched', label: 'Matching columns', cls: 'num', render: (f) => `${f.matched} / ${f.total_columns}` },
        { key: 'importable', label: 'Can import', render: (f) => UI.badge(f.importable ? 'OK' : 'N', f.importable ? 'yes' : 'no') },
        { key: 'reason', label: 'Details', cls: 'wrap', render: (f) => UI.esc(f.reason) },
      ], fit.slice(0, 4)) : '';
    targetHelp();
  }

  function targetHelp() {
    const t = W.targets.find((x) => x.table === $('target').value);
    if (!t) return;
    const f = (W.fit || []).find((x) => x.table === t.table);
    const warn = f && !f.importable
      ? `<div class="notice danger" style="margin-bottom:8px">This file does not fit <b>${UI.esc(t.label)}</b>: ${UI.esc(f.reason)}.
          ${(W.fit.find((x) => x.recommended) || {}).label ? `Choose <b>${UI.esc(W.fit.find((x) => x.recommended).label)}</b> instead.` : ''}</div>` : '';
    $('targetHelp').innerHTML = `${warn}Required columns for <b>${UI.esc(t.table)}</b>: ${t.required.map((c) => `<code>${c}</code>`).join(' ') || 'none'}.
      ${t.table === 'STUDENT_PERFORMANCE' ? 'Use this for performance datasets without names/emails; a file\'s StudentID is stored as EXTERNAL_REF, never as the Oracle student key. Unmatched columns are kept as JSON.' : ''}
      Missing required data is never invented.`;
  }

  async function suggest() {
    await UI.busy($('suggestBtn'), async () => {
      try {
        const r = await API.post(`/api/datasets/${W.fileId}/suggest-mapping`, { target_table: $('target').value, date_order: $('dateOrder').value });
        showMapping(r);
      } catch (e) { UI.error(e); }
    });
  }

  /* ---------------- step 3: mapping ---------------- */
  function confClass(c) { return c >= 0.9 ? 'high' : c >= 0.6 ? 'mid' : 'low'; }

  function showMapping(r) {
    W.imp = r;
    const imp = r.import;
    $('mapTitle').textContent = `Map columns · ${imp.target_table} (import #${imp.import_id})`;
    renderCompat(r.compatibility);
    const req = r.target_columns.filter((c) => c.required).map((c) => c.name);
    const mapped = new Set(r.mappings.map((m) => m.target_column).filter(Boolean));
    $('reqCols').innerHTML = `<div class="req-list">Required: ${req.map((c) => UI.badge(mapped.has(c) ? 'OK' : 'MISSING', c)).join(' ') || '<span class="muted">none</span>'}
      <span class="muted">· <code>SOURCE_IMPORT_ID</code> is filled automatically.</span></div>`;
    const samples = {};
    (W.preview ? W.preview.profile.columns : []).forEach((c) => { samples[c.name] = c.sample; });
    const options = (sel) => ['<option value="">— ignore —</option>']
      .concat(r.target_columns.map((c) => `<option value="${c.name}" ${c.name === sel ? 'selected' : ''}>${c.name}${c.required ? ' *' : ''} (${c.type})</option>`)).join('');
    $('mapTable').innerHTML = UI.table([
      { key: 'source_column', label: 'Source column (file)', render: (m) => `<b>${UI.esc(m.source_column)}</b>` },
      { key: 's', label: 'Sample', cls: 'wrap', render: (m) => (samples[m.source_column] || []).map((s) => `<code>${UI.esc(s)}</code>`).join(' ') },
      { key: '_arrow', label: '', render: () => '<span class="map-arrow">→</span>' },
      { key: 'target_column', label: 'Oracle column (destination)', render: (m) => `<select data-src="${UI.esc(m.source_column)}" data-f="target">${options(m.target_column)}</select>` },
      { key: 'transform', label: 'Transform', render: (m) => `<select data-src="${UI.esc(m.source_column)}" data-f="transform">${TRANSFORMS.map((t) => `<option ${t === m.transform ? 'selected' : ''}>${t}</option>`).join('')}</select>` },
      { key: 'confidence', label: 'Confidence', cls: 'num', render: (m) => m.is_user_modified === 'Y' ? UI.badge('OK', 'edited')
        : `<span class="conf ${confClass(m.confidence || 0)}">${Math.round((m.confidence || 0) * 100)}%</span>` },
      { key: '_note', label: 'What happens', cls: 'wrap', render: (m) => `<span class="map-note" data-note="${UI.esc(m.source_column)}"></span>` },
    ], r.mappings);
    $('mapTable').querySelectorAll('select[data-f=target]').forEach((s) => s.addEventListener('change', () => {
      const tr = $('mapTable').querySelector(`select[data-f=transform][data-src="${CSS.escape(s.dataset.src)}"]`);
      if (s.value === 'EXTRA_ATTRIBUTES') tr.value = 'TO_JSON_EXTRA';
      else if (tr.value === 'TO_JSON_EXTRA') tr.value = 'NONE';
      if (s.value === 'DEPT_ID' && tr.value === 'NONE') tr.value = 'LOOKUP_DEPT';
      updateMapNotes();
    }));
    updateMapNotes();
    step(3);
  }

  /* Explain each mapping in plain words and list columns that will not be imported. */
  function updateMapNotes() {
    const cols = Object.fromEntries(W.imp.target_columns.map((c) => [c.name, c]));
    const chosen = {};
    const ignored = [];
    $('mapTable').querySelectorAll('select[data-f=target]').forEach((s) => {
      const target = s.value;
      const note = $('mapTable').querySelector(`[data-note="${CSS.escape(s.dataset.src)}"]`);
      let html;
      if (!target) { html = '<span class="diff-minus">Not imported</span>'; ignored.push(s.dataset.src); }
      else if (target === 'EXTRA_ATTRIBUTES') html = 'Kept as JSON in <code>EXTRA_ATTRIBUTES</code>';
      else if (chosen[target]) html = `<span class="diff-minus">Duplicate: ${UI.esc(chosen[target])} already maps to ${target}</span>`;
      else {
        const c = cols[target] || {};
        if (c.fk && target !== 'DEPT_ID') html = `<span class="diff-change">Must be an existing Oracle ${UI.esc(c.fk)} ID (checked in validation)</span>`;
        else if (target === 'DEPT_ID') html = 'Department code/name is looked up in DEPARTMENTS';
        else if (target === 'EXTERNAL_REF') html = 'Stored as the file\'s own reference (not an Oracle key)';
        else html = `Inserted into <code>${target}</code>${c.required ? ' (required)' : ''}`;
      }
      if (target && target !== 'EXTRA_ATTRIBUTES') chosen[target] = chosen[target] || s.dataset.src;
      note.innerHTML = html;
    });
    $('mapNotice').innerHTML = ignored.length
      ? `<div class="notice warn">${ignored.length} column(s) will <b>not</b> be imported: ${ignored.map((c) => `<code>${UI.esc(c)}</code>`).join(' ')}.
          Map them to a column${W.imp.import.target_table === 'STUDENT_PERFORMANCE' ? ' or to EXTRA_ATTRIBUTES (JSON)' : ''} if you want to keep them.</div>`
      : '<div class="notice">Every file column is mapped. Nothing is dropped.</div>';
  }

  function renderCompat(c) {
    $('compat').innerHTML = UI.badge(c.status) + ` <small class="muted">${UI.esc(c.message)}</small>`;
  }

  function collectMappings() {
    return W.imp.mappings.map((m) => {
      const q = (f) => $('mapTable').querySelector(`select[data-f=${f}][data-src="${CSS.escape(m.source_column)}"]`);
      return { source_column: m.source_column, target_column: q('target').value || null, transform: q('transform').value };
    });
  }

  async function validate() {
    await UI.busy($('validateBtn'), async () => {
      try {
        const r = await API.put(`/api/datasets/imports/${W.imp.import.import_id}/mapping`, { mappings: collectMappings() });
        W.imp = r;
        renderCompat(r.compatibility);
        if (r.compatibility.status === 'INCOMPATIBLE') {
          showMapping(r);
          UI.toast(r.compatibility.message, 'error', 9000);
          return;
        }
        const v = await API.post(`/api/datasets/imports/${r.import.import_id}/validate`);
        showValidation(v);
      } catch (e) {
        const fields = (e.detail && e.detail.fields) || {};
        const detail = Object.entries(fields).map(([k, m]) => `${k}: ${m}`).join('; ');
        UI.error({ message: e.message + (detail ? ' ' + detail : '') });
      }
    });
  }

  /* ---------------- step 4: validation + import ---------------- */
  function showValidation(v) {
    W.validation = v;
    $('valSummary').innerHTML = `<div class="stat-row">
      ${[['Total rows', v.total_rows], ['Valid rows', v.valid_rows], ['Rows with errors', v.error_rows], ['Already in Oracle', v.duplicates_in_db]]
        .map(([k, n]) => `<div class="stat"><div class="k">${k}</div><div class="v">${UI.fmtNum(n)}</div></div>`).join('')}</div>
      ${Object.keys(v.errors_by_code).length ? `<div class="notice warn">Errors by type: ${Object.entries(v.errors_by_code).map(([k, n]) => `<code>${UI.esc(k)}</code> × ${n}`).join(', ')}</div>`
        : '<div class="notice">All rows passed validation.</div>'}`;
    $('valErrors').innerHTML = v.errors.length ? '<h3>Invalid rows (first 200)</h3>' + UI.table([
      { key: 'row', label: 'File row', cls: 'num' }, { key: 'column', label: 'Column' }, { key: 'code', label: 'Error', render: (e) => UI.badge('FAILED', e.code) },
      { key: 'message', label: 'Message', cls: 'wrap' }, { key: 'raw', label: 'Value', render: (e) => `<code>${UI.esc(e.raw)}</code>` },
    ], v.errors) : '';
    document.querySelector('input[name=mode][value=STRICT]').disabled = !v.can_import_strict;
    document.querySelector('input[name=mode][value=VALID_ROWS_ONLY]').checked = !v.can_import_strict;
    document.querySelector('input[name=mode][value=STRICT]').checked = v.can_import_strict;
    $('confirmChk').checked = false;
    $('importBtn').disabled = true;
    $('importBtn').dataset.allowed = v.can_import_valid_only ? '1' : '';
    $('importResult').innerHTML = v.can_import_valid_only ? '' : '<div class="notice danger">No valid rows - nothing can be imported. Fix the file or the mapping.</div>';
    step(4);
  }

  async function runImport() {
    const mode = document.querySelector('input[name=mode]:checked').value;
    const v = W.validation;
    const ok = await UI.confirm({
      title: 'Import into Oracle?', confirmLabel: 'Import',
      message: `${mode === 'STRICT' ? v.valid_rows : v.valid_rows} row(s) will be inserted into ${W.imp.import.target_table} in one transaction (mode ${mode}). A safety backup is created first.`,
    });
    if (!ok) return;
    await UI.busy($('importBtn'), async () => {
      try {
        const r = await API.post(`/api/datasets/imports/${W.imp.import.import_id}/execute`, { mode, confirm: true });
        $('importResult').innerHTML = `<div class="notice ${r.status === 'SUCCESS' ? '' : 'warn'}"><b>${UI.esc(r.status)}</b> - ${UI.esc(r.message)}
          Inserted ${UI.fmtNum(r.inserted_rows)} row(s) in ${UI.fmtMs(r.duration_ms)}. Safety backup #${r.pre_import_backup_id}.
          <div class="actions section"><button class="btn sm" id="viewRecords">View imported records</button>
          <a class="btn sm cyan" href="/explorer.html?${new URLSearchParams({ table: W.imp.import.target_table, field: 'SOURCE_IMPORT_ID', q: r.import_id })}">Open in Database Explorer →</a>
          <a class="btn sm" href="/backups.html">Backups →</a></div></div>`;
        $('viewRecords').onclick = () => showRecords(r.import_id);
        $('importBtn').disabled = true;
        UI.toast(`Import #${r.import_id}: ${r.status}`, r.status === 'SUCCESS' ? 'success' : 'warn');
      } catch (e) {
        $('importResult').innerHTML = `<div class="notice danger"><b>Import failed:</b> ${UI.esc(e.message)}</div>`;
      }
    });
  }

  /* ---------------- files & history ---------------- */
  async function loadFiles() {
    UI.loading($('files'));
    try {
      const rows = await API.get('/api/datasets');
      $('files').innerHTML = UI.table([
        { key: 'file_id', label: 'ID', render: (r) => '#' + r.file_id }, { key: 'original_filename', label: 'File' },
        { key: 'source_name', label: 'Source' }, { key: 'detected_type', label: 'Type' },
        { key: 'file_size_bytes', label: 'Size', cls: 'num', render: (r) => UI.fmtBytes(r.file_size_bytes) },
        { key: 'row_count', label: 'Rows', cls: 'num', render: (r) => UI.fmtNum(r.row_count) },
        { key: 'column_count', label: 'Cols', cls: 'num' }, { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) },
        { key: 'successful_imports', label: 'Imports', cls: 'num' },
        { key: 'uploaded_at', label: 'Uploaded', render: (r) => `${UI.fmtDate(r.uploaded_at)} · ${UI.esc(r.uploaded_by)}` },
        { key: '_a', label: '', render: (r) => `<span class="actions"><button class="btn sm" data-open="${r.file_id}">Preview / import</button>
          ${App.can('DBA') ? `<button class="btn sm danger" data-delfile="${r.file_id}">Delete file</button>` : ''}</span>` },
      ], rows, { empty: 'No datasets uploaded yet.' });
      $('files').querySelectorAll('[data-open]').forEach((b) => b.onclick = () => openFile(b.dataset.open));
      $('files').querySelectorAll('[data-delfile]').forEach((b) => b.onclick = async () => {
        const ok = await UI.confirm({ title: `Delete uploaded file #${b.dataset.delfile}?`, danger: true, confirmLabel: 'Delete file',
          message: 'The uploaded file is removed from storage. Rows already imported into Oracle and the import history are kept.' });
        if (!ok) return;
        try { await API.del(`/api/datasets/${b.dataset.delfile}`); UI.toast('File deleted', 'success'); loadFiles(); } catch (e) { UI.error(e); }
      });
    } catch (e) { UI.errorBox($('files'), e); }
  }

  async function loadHistory() {
    UI.loading($('history'));
    try {
      const res = await API.get('/api/datasets/imports' + API.qs({ page: histState.page }));
      $('history').innerHTML = UI.table([
        { key: 'import_id', label: 'ID', render: (r) => '#' + r.import_id },
        { key: 'original_filename', label: 'File', render: (r) => `${UI.esc(r.original_filename)}<div class="muted" style="font-size:.75rem">${UI.esc(r.source_name || '')}</div>` },
        { key: 'target_table', label: 'Target' }, { key: 'import_mode', label: 'Mode' },
        { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) + (r.error_message ? `<div class="muted" style="font-size:.75rem;white-space:normal">${UI.esc(r.error_message)}</div>` : '') },
        { key: 'inserted_rows', label: 'Inserted', cls: 'num', render: (r) => UI.fmtNum(r.inserted_rows) },
        { key: 'error_rows', label: 'Errors', cls: 'num', render: (r) => UI.fmtNum(r.error_rows) },
        { key: 'skipped_duplicates', label: 'Dupes', cls: 'num', render: (r) => UI.fmtNum(r.skipped_duplicates) },
        { key: 'pre_import_backup_id', label: 'Backup', render: (r) => r.pre_import_backup_id ? '#' + r.pre_import_backup_id : '-' },
        { key: 'finished_at', label: 'Finished', render: (r) => UI.fmtDate(r.finished_at) },
        { key: '_a', label: '', render: (r) => `<span class="actions">
          <button class="btn sm" data-rec="${r.import_id}">Records</button><button class="btn sm" data-err="${r.import_id}">Errors</button>
          ${App.can('DBA') && ['SUCCESS', 'PARTIAL'].includes(r.status) ? `<button class="btn sm danger" data-rev="${r.import_id}">Revert</button>` : ''}</span>` },
      ], res.rows, { empty: 'No imports yet.' });
      $('history').querySelectorAll('[data-rec]').forEach((b) => b.onclick = () => showRecords(b.dataset.rec));
      $('history').querySelectorAll('[data-err]').forEach((b) => b.onclick = () => showErrors(b.dataset.err));
      $('history').querySelectorAll('[data-rev]').forEach((b) => b.onclick = () => revert(b.dataset.rev));
      UI.pager($('historyPager'), res, (p) => { histState.page = p; loadHistory(); });
    } catch (e) { UI.errorBox($('history'), e); }
  }

  async function showRecords(id, page = 1) {
    try {
      const r = await API.get(`/api/datasets/imports/${id}/records` + API.qs({ page }));
      const keys = r.rows.length ? Object.keys(r.rows[0]).filter((k) => !['CREATED_AT', 'UPDATED_AT'].includes(k)) : [];
      const m = UI.modal({ title: `Oracle records from import #${id} (${r.table})`, wide: true,
        body: UI.table(keys.map((k) => ({ key: k, label: k, render: (row) => UI.esc(String(row[k] === null ? '' : row[k]).slice(0, 60)) })), r.rows,
          { empty: 'No rows from this import are currently in Oracle (reverted, or removed by a restore).' }) + '<div id="recPager"></div>' });
      UI.pager(m.body.querySelector('#recPager'), r, (p) => { m.close(); showRecords(id, p); });
    } catch (e) { UI.error(e); }
  }

  async function showErrors(id) {
    try {
      const r = await API.get(`/api/datasets/imports/${id}/errors` + API.qs({ size: 200 }));
      UI.modal({ title: `Import #${id} errors (${r.total})`, wide: true,
        body: UI.table([{ key: 'source_row_no', label: 'Row', cls: 'num' }, { key: 'column_name', label: 'Column' },
          { key: 'error_code', label: 'Code', render: (e) => UI.badge('FAILED', e.error_code) }, { key: 'error_message', label: 'Message', cls: 'wrap' },
          { key: 'raw_value', label: 'Value', render: (e) => `<code>${UI.esc(e.raw_value)}</code>` }], r.rows, { empty: 'No errors recorded.' })
          + `<p class="muted">${UI.esc(r.note)}</p>` });
    } catch (e) { UI.error(e); }
  }

  async function revert(id) {
    try {
      const p = await API.get(`/api/datasets/imports/${id}/revert-preview`);
      if (!p.can_revert) {
        UI.modal({ title: `Cannot revert import #${id}`, body: `<p>${p.rows_to_delete ? '' : 'No rows from this import remain in Oracle. '}
          ${Object.keys(p.dependents).length ? 'Other records depend on these rows: ' + Object.entries(p.dependents).map(([k, v]) => `${UI.esc(k)} (${v})`).join(', ') + '.' : ''}</p>
          <p class="muted">${UI.esc(p.note || '')}</p>` });
        return;
      }
      const c = await UI.confirm({ title: `Revert import #${id}?`, danger: true, confirmLabel: 'Delete imported rows',
        message: `${p.rows_to_delete} row(s) will be deleted from ${p.table}. A safety backup is created first.`, requireText: p.confirm_text_required });
      if (!c) return;
      const r = await API.del(`/api/datasets/imports/${id}`, { confirm_text: c.text });
      UI.toast(`Reverted: ${r.rows_deleted} row(s) deleted (safety backup #${r.safety_backup_id})`, 'success', 7000);
      loadHistory();
    } catch (e) { UI.error(e); }
  }

  async function checkSchemas() {
    UI.loading($('schemas'));
    try {
      const rows = await API.get('/api/datasets/sample-schemas/status');
      $('schemas').innerHTML = UI.table([{ key: 'schema', label: 'Schema' },
        { key: 'installed_and_visible', label: 'Visible to app', render: (r) => UI.badge(r.installed_and_visible ? 'OK' : 'N', r.installed_and_visible ? 'yes' : 'no') },
        { key: 'tables', label: 'Tables', cls: 'num' }, { key: 'approx_rows', label: 'Approx. rows (stats)', cls: 'num', render: (r) => UI.fmtNum(r.approx_rows) }], rows)
        + '<p class="muted">"No" can also mean the schema exists but the app account has no SELECT grant on it.</p>';
    } catch (e) { UI.errorBox($('schemas'), e); }
  }

  /* ---------------- tabs ---------------- */
  function switchTab(name) {
    document.querySelectorAll('#tabs .tab').forEach((t) => t.classList.toggle('active', t.dataset.tab === name));
    document.querySelectorAll('[data-panel]').forEach((p) => { p.hidden = p.dataset.panel !== name; });
    if (name === 'files') loadFiles();
    if (name === 'history') loadHistory();
  }

  App.ready(async () => {
    UI.tabs($('tabs'), switchTab);
    document.querySelectorAll('[data-goto]').forEach((b) => b.onclick = () => step(Number(b.dataset.goto)));
    $('uploadBtn').onclick = upload;
    $('suggestBtn').onclick = suggest;
    $('validateBtn').onclick = validate;
    $('importBtn').onclick = runImport;
    $('confirmChk').onchange = () => { $('importBtn').disabled = !($('confirmChk').checked && $('importBtn').dataset.allowed); };
    $('reloadFiles').onclick = loadFiles;
    $('reloadHistory').onclick = loadHistory;
    $('checkSchemas').onclick = checkSchemas;
    const drop = $('drop');
    ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('drag'); }));
    ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('drag'); }));
    drop.addEventListener('drop', (e) => { if (e.dataTransfer.files.length) $('file').files = e.dataTransfer.files; });
    try {
      const [targets, settings] = await Promise.all([API.get('/api/datasets/targets'), API.get('/api/settings')]);
      W.targets = targets;
      $('maxMb').textContent = settings.environment.max_upload_mb;
      $('target').innerHTML = targets.map((t) => `<option value="${t.table}" ${t.table === 'STUDENT_PERFORMANCE' ? 'selected' : ''}>${UI.esc(t.label)} (${t.table})</option>`).join('');
      $('target').onchange = targetHelp;
      targetHelp();
    } catch (e) { UI.error(e); }
    if (UI.param('file')) openFile(UI.param('file'));
  });
})();
