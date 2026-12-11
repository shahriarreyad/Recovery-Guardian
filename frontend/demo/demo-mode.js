/* Demo Mode for the static (no backend, no database) deployment.
 *
 * Loaded before js/api.js on every page. It answers the app's own /api/... requests
 * in the browser from demo/demo-data.js (fictional data built from data/seed_small.sql
 * by scripts/build_demo_data.py). Read-only pages work; anything that would change
 * data needs the live Oracle database and is answered with a clear "not available
 * in Demo Mode" error. Nothing is sent anywhere and nothing is stored on a server.
 */
(function () {
  const D = window.RG_DEMO_DATA;
  if (!D) return;

  const DEMO_PASSWORD = '11111111';
  const SESSION_KEY = 'rg-demo-session';
  const UNAVAILABLE = 'Not available in Demo Mode: this action needs the live Oracle database. '
    + 'The online demo shows sample data only.';

  /* ---------- move the demo week to "today" (whole days, so 02:00 backups stay at 02:00) ---------- */
  const pad = (n) => String(n).padStart(2, '0');
  const fmtLocal = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  const shiftDays = Math.max(0, Math.floor((Date.now() - new Date(D.anchor).getTime()) / 86400000));
  const TS = /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?![.\d])/g;   // event times only (record dates carry fractions)
  const shiftTs = (s) => { const d = new Date(s); d.setDate(d.getDate() + shiftDays); return fmtLocal(d); };
  (function walk(o) {
    if (!shiftDays) return;
    for (const k of Object.keys(o)) {
      const v = o[k];
      if (typeof v === 'string') { if (v.length >= 19 && TS.test(v)) o[k] = v.replace(TS, shiftTs); TS.lastIndex = 0; }
      else if (v && typeof v === 'object') walk(v);
    }
  })(D);
  const norm = (s) => (s ? (s.length === 16 ? s + ':00' : s.length === 10 ? s + 'T00:00:00' : s.slice(0, 19)) : '');
  const nowLocal = () => fmtLocal(new Date());

  /* ---------- helpers ---------- */
  class Fail { constructor(status, code, message) { Object.assign(this, { status, code, message }); } }
  const fail = (status, code, message) => { throw new Fail(status, code, message); };
  const unavailable = () => fail(403, 'DEMO_MODE', UNAVAILABLE);
  const page = (rows, q, size) => {
    const s = Math.max(1, Math.min(100, Number(q.get('size')) || size));
    const total = rows.length;
    const p = Math.min(Math.max(1, Number(q.get('page')) || 1), Math.max(1, Math.ceil(total / s)));
    return { page: p, size: s, total, rows: rows.slice((p - 1) * s, p * s) };
  };
  const newestFirst = (a, b) => (a.started_at < b.started_at ? 1 : -1);
  const strip = (o, ...keys) => { const c = { ...o }; keys.forEach((k) => delete c[k]); return c; };
  const metaOf = (t) => D.meta.find((m) => m.name === String(t).toUpperCase()) || fail(404, 'NOT_FOUND', `Unknown table ${t}.`);
  const counts = () => Object.fromEntries(D.meta.map((m) => [m.name, D.records[m.name].length]));
  const okBackups = () => D.backups.filter((b) => b.status === 'SUCCESS');
  const usable = (b) => b.status === 'SUCCESS' && !['CORRUPTED', 'MISSING', 'VERIFY_FAILED'].includes(b.integrity_status);
  const session = () => { try { return sessionStorage.getItem(SESSION_KEY) === '1'; } catch (e) { return false; } };
  const userOut = () => ({ ...D.user, csrf_token: 'demo' });

  /* ---------- Database Explorer search, same rules as src/database/repository.py ---------- */
  function filterRows(meta, q, field) {
    const rows = D.records[meta.name];
    q = String(q || '').trim().slice(0, 100);
    if (!q) return rows;
    const cols = Object.fromEntries(meta.columns.map((c) => [c.name, c]));
    const text = (c, v) => (v === null || v === undefined ? '' : cols[c].type === 'date' ? String(v).slice(0, 10) : String(v).toUpperCase());
    const Q = q.toUpperCase();
    if (field) {
      const c = cols[String(field).toUpperCase()];
      if (!c || ['json', 'timestamp'].includes(c.type)) fail(422, 'VALIDATION_ERROR', `Column '${field}' cannot be searched.`);
      if (['int', 'float'].includes(c.type)) {
        const n = Number(q);
        if (Number.isNaN(n)) fail(422, 'VALIDATION_ERROR', `Enter a number to search ${c.name}.`);
        return rows.filter((r) => r[c.name] !== null && Number(r[c.name]) === n);
      }
      return rows.filter((r) => text(c.name, r[c.name]).includes(Q));
    }
    const isInt = /^\d{1,12}$/.test(q);
    const num = !isInt && q.includes('.') && !Number.isNaN(Number(q)) ? Number(q) : null;
    const floats = meta.columns.filter((c) => c.type === 'float').map((c) => c.name);
    return rows.filter((r) => meta.search_columns.some((c) => text(c, r[c]).includes(Q))
      || (isInt && meta.id_columns.some((c) => r[c] !== null && Number(r[c]) === Number(q)))
      || (num !== null && floats.some((c) => r[c] !== null && Number(r[c]) === num)));
  }

  function sortRows(meta, rows, sort, order) {
    const key = meta.columns.some((c) => c.name === String(sort || '').toUpperCase()) ? String(sort).toUpperCase() : meta.pk;
    const dir = String(order).toLowerCase() === 'desc' ? -1 : 1;
    return [...rows].sort((a, b) => {
      const x = a[key]; const y = b[key];
      if (x === y) return a[meta.pk] - b[meta.pk];
      if (x === null || x === undefined) return 1;          // Oracle: NULLS LAST for ASC
      if (y === null || y === undefined) return -1;
      return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))) * dir;
    });
  }

  const LOOKUP_LABEL = {
    STUDENTS: (r) => `${r.STUDENT_CODE} - ${r.FULL_NAME}`, TEACHERS: (r) => r.FULL_NAME,
    COURSES: (r) => `${r.COURSE_CODE} - ${r.TITLE}`, DEPARTMENTS: (r) => `${r.DEPT_CODE} - ${r.DEPT_NAME}`,
  };

  /* ---------- recovery: simulated preview built from the demo history ---------- */
  const previews = {};
  let previewSeq = 100;

  function changesAfter(ts) {
    const agg = {};
    D.changes.filter((c) => c.at > ts).forEach((c) => { const k = c.table + '|' + c.op; agg[k] = (agg[k] || 0) + c.n; });
    return Object.entries(agg).map(([k, n]) => { const [table_name, operation] = k.split('|'); return { table_name, operation, n }; })
      .sort((a, b) => (a.table_name + a.operation).localeCompare(b.table_name + b.operation));
  }

  function makePreview(backupId) {
    const b = D.backups.find((x) => x.job_id === Number(backupId));
    if (!b) fail(404, 'NOT_FOUND', `Backup #${backupId} not found.`);
    if (b.status !== 'SUCCESS') fail(409, 'INVALID_STATE', `Backup #${b.job_id} did not complete and cannot be restored.`);
    if (!usable(b)) fail(409, 'INTEGRITY_FAILED', `Backup #${b.job_id} failed integrity verification (${b.integrity_status}). It cannot be restored.`);
    const live = counts();
    const upd = {};
    changesAfter(b.started_at).filter((c) => c.operation === 'U').forEach((c) => { upd[c.table_name] = c.n; });
    const changes = b.tables.map((t) => {
      const now = live[t.table_name];
      return { table: t.table_name, backup_rows: t.row_count, live_rows: now,
        to_insert: Math.max(0, t.row_count - now), to_delete: Math.max(0, now - t.row_count),
        to_update: Math.min(upd[t.table_name] || 0, t.row_count, now) };
    });
    const id = ++previewSeq;
    const exp = new Date(Date.now() + 10 * 60000);
    previews[id] = { b, changes };
    const warnings = ['Demo Mode: this preview is simulated from the sample data. Restoring is disabled because there is no live database.'];
    const since = { I: 0, U: 0, D: 0 };
    changesAfter(b.started_at).forEach((c) => { since[c.operation] += c.n; });
    if (since.I) warnings.push(`${since.I} row(s) inserted after backup #${b.job_id} will be lost.`);
    if (since.U) warnings.push(`${since.U} update(s) made after backup #${b.job_id} will be reverted.`);
    const perf = changes.find((c) => c.table === 'STUDENT_PERFORMANCE');
    if (perf && perf.to_delete) warnings.push(`${perf.to_delete} row(s) that came from dataset import #1 will be removed.`);
    if (!changes.some((c) => c.to_insert || c.to_delete || c.to_update)) warnings.push('The live data already matches this snapshot. Restoring would change nothing.');
    if (b.integrity_status === 'UNVERIFIED') warnings.push(`Backup #${b.job_id} has not been verified yet; the checksum is verified before a real restore.`);
    return { recovery_id: id, backup_id: b.job_id, backup_started_at: b.started_at, changes, warnings,
      confirm_text_required: `RESTORE ${b.job_id}`, confirm_token: 'demo', expires_at: fmtLocal(exp) };
  }

  function previewRows(id, table, kind) {
    const p = previews[id] || fail(404, 'NOT_FOUND', 'Preview not found or expired. Generate a new preview.');
    const meta = metaOf(table);
    const c = p.changes.find((x) => x.table === meta.name) || {};
    const LIMIT = 20;
    const rows = D.records[meta.name];
    let out = [];
    if (kind === 'insert' || kind === 'delete') {
      const n = Math.min(LIMIT, kind === 'insert' ? c.to_insert : c.to_delete);
      out = kind === 'delete' ? rows.slice(-n) : rows.slice(0, n);
    } else {
      const n = Math.min(LIMIT, c.to_update || 0);
      const before = D.pay_before || {};
      const changedPays = meta.name === 'PAYMENTS' ? rows.filter((r) => before[r.PAYMENT_ID]) : [];
      const pick = (changedPays.length ? changedPays : rows).slice(0, n);
      const f = meta.columns.find((col) => col.type === 'float' && col.name !== meta.pk);
      out = pick.map((r) => {
        const old = { ...r };
        if (before[r.PAYMENT_ID] && meta.name === 'PAYMENTS') old.STATUS = before[r.PAYMENT_ID];
        else if (f && r[f.name] !== null) old[f.name] = Math.round((r[f.name] - (r[f.name] > 100 ? 1500 : 0.12)) * 100) / 100;
        return { before: r, after: old };   // like the backend: before = live row, after = snapshot row
      });
    }
    return { table: meta.name, kind, limit: LIMIT, rows: out };
  }

  /* ---------- AI assistant: the project's offline rule-based answers ---------- */
  const INTENTS = [
    ['import', ['import', 'dataset', 'upload']],
    ['failed_backup', ['fail', 'error', 'why']],
    ['latest', ['latest', 'last successful', 'most recent', 'last backup']],
    ['suspicious', ['suspicious', 'deletion', 'deleted', 'anomal', 'what happened', 'unusual', 'incident']],
    ['affected', ['affected', 'how many records', 'how many rows', 'lost']],
    ['recommend', ['suitable', 'safest', 'safe', 'recommend', 'which backup', 'restore', 'recover']],
    ['summary', ['summar', 'activity', 'overview', 'status']],
  ];
  function ask(question) {
    const q = String(question || '').trim();
    if (!q) fail(422, 'VALIDATION_ERROR', 'Please type a question.');
    const lq = q.toLowerCase();
    const intent = (INTENTS.find(([, words]) => words.some((w) => lq.includes(w))) || ['summary'])[0];
    return { mode: 'fallback', answer: D.ai.answers[intent], confidence: 'RULE_BASED', referenced_ids: [],
      recommendation: D.ai.recommendation, ai_error: null,
      disclaimer: 'Demo Mode: answers come from the offline rule-based assistant over the sample data (Gemini is not connected). '
        + 'The assistant only reads metadata and cannot restore data.' };
  }

  /* ---------- routes ---------- */
  const routes = [];
  const on = (method, pattern, fn) => routes.push([method, new RegExp('^' + pattern + '$'), fn]);

  on('GET', '/api/auth/csrf', () => ({ csrf_token: 'demo' }));
  on('POST', '/api/auth/login', (m, q, body) => {
    if (String(body.username || '').trim() !== D.user.username || body.password !== DEMO_PASSWORD) {
      fail(401, 'INVALID_CREDENTIALS', `Invalid username or password. Demo login: ${D.user.username} / ${DEMO_PASSWORD}`);
    }
    sessionStorage.setItem(SESSION_KEY, '1');
    return userOut();
  });
  on('POST', '/api/auth/logout', () => { sessionStorage.removeItem(SESSION_KEY); return { logged_out: true }; });
  on('GET', '/api/auth/me', () => userOut());

  on('GET', '/api/health/db', () => ({ connected: true, server_version: 'Demo data - no live Oracle database', dsn: 'demo' }));
  on('GET', '/api/dashboard/summary', () => {
    const c = counts();
    const integrity = {};
    okBackups().forEach((b) => { integrity[b.integrity_status] = (integrity[b.integrity_status] || 0) + 1; });
    const last = [...okBackups()].sort(newestFirst)[0];
    return {
      database: { connected: true, server_version: 'Demo data - no live Oracle database', dsn: 'demo' },
      table_counts: c, total_records: Object.values(c).reduce((a, b) => a + b, 0),
      backups: { total: D.backups.length, success: okBackups().length, failed: D.backups.filter((b) => b.status === 'FAILED').length, running: 0 },
      integrity,
      last_successful_backup: last ? { job_id: last.job_id, started_at: last.started_at, total_records: last.total_records } : null,
      recent_recoveries: D.recoveries.filter((r) => r.status !== 'CANCELLED').slice(0, 5).map((r) => strip(r, 'logs')),
      active_alerts: D.alerts.filter((a) => a.status !== 'RESOLVED').slice().reverse(),
      open_alert_count: D.alerts.filter((a) => a.status === 'OPEN').length,
      imports: { count: D.imports.length, rows: D.imports.reduce((a, i) => a + (i.inserted_rows || 0), 0) },
    };
  });
  on('GET', '/api/dashboard/activity', (m, q) => {
    const days = Math.max(1, Math.min(90, Number(q.get('days')) || 7));
    const from = new Date(); from.setHours(0, 0, 0, 0); from.setDate(from.getDate() - days + 1);
    const agg = {};
    D.changes.filter((c) => c.at >= fmtLocal(from)).forEach((c) => { const k = c.at.slice(0, 10) + '|' + c.op; agg[k] = (agg[k] || 0) + c.n; });
    return { changes: Object.entries(agg).map(([k, n]) => { const [day, operation] = k.split('|'); return { day, operation, n }; }) };
  });

  on('GET', '/api/records/meta', () => D.meta);
  on('GET', '/api/records/(\\w+)', (m, q) => {
    const meta = metaOf(m[1]);
    const rows = sortRows(meta, filterRows(meta, q.get('q'), q.get('field')), q.get('sort'), q.get('order'));
    return { table: meta.name, q: String(q.get('q') || '').trim(), ...page(rows, q, 20) };
  });
  on('GET', '/api/records/(\\w+)/(\\d+)', (m) => {
    const meta = metaOf(m[1]);
    return D.records[meta.name].find((r) => r[meta.pk] === Number(m[2])) || fail(404, 'NOT_FOUND', `${meta.label} #${m[2]} not found.`);
  });
  on('GET', '/api/lookups/(\\w+)', (m, q) => {
    const meta = metaOf(m[1]);
    const label = LOOKUP_LABEL[meta.name] || ((r) => String(r[meta.pk]));
    const s = String(q.get('q') || '').trim().toUpperCase();
    return D.records[meta.name].map((r) => ({ id: r[meta.pk], label: label(r) }))
      .filter((r) => !s || r.label.toUpperCase().includes(s) || String(r.id) === s)
      .sort((a, b) => a.label.localeCompare(b.label)).slice(0, Number(q.get('limit')) || 50);
  });

  on('GET', '/api/backups', (m, q) => {
    const status = q.get('status');
    const rows = D.backups.filter((b) => !status || b.status === status).sort(newestFirst).map((b) => strip(b, 'tables'));
    return { ...page(rows, q, 25), stats: { total: D.backups.length, success: okBackups().length, failed: D.backups.length - okBackups().length } };
  });
  on('GET', '/api/backups/schedule', () => ({ interval_minutes: 1440, verify_interval_minutes: 360, scheduler: { running: false, jobs: [] } }));
  on('GET', '/api/backups/successful', () => okBackups().sort(newestFirst).map((b) => strip(b, 'tables')));
  on('GET', '/api/backups/(\\d+)', (m) => D.backups.find((b) => b.job_id === Number(m[1])) || fail(404, 'NOT_FOUND', `Backup #${m[1]} not found.`));

  on('GET', '/api/recovery/timeline', (m, q) => {
    const from = norm(q.get('from')) || '0000'; const to = norm(q.get('to')) || '9999';
    const inRange = (t) => t >= from && t <= to;
    return { backups: D.backups.filter((b) => inRange(b.started_at)).map((b) => strip(b, 'tables')),
      alerts: D.alerts.filter((a) => inRange(a.window_start || a.detected_at)),
      recoveries: D.recoveries.filter((r) => inRange(r.started_at)).map((r) => strip(r, 'logs')) };
  });
  on('GET', '/api/recovery/nearest', (m, q) => {
    const ts = norm(q.get('ts')) || fail(422, 'VALIDATION_ERROR', 'Choose a timestamp.');
    const list = D.backups.filter(usable).sort((a, b) => (a.started_at < b.started_at ? -1 : 1));
    const before = list.filter((b) => b.started_at <= ts).pop() || null;
    const after = list.find((b) => b.started_at > ts) || null;
    let changes = null;
    if (before) {
      const by = changesAfter(before.started_at);
      const sum = (op) => by.filter((c) => c.operation === op).reduce((a, c) => a + c.n, 0);
      changes = { inserts: sum('I'), updates: sum('U'), deletes: sum('D'), by_table: by };
    }
    return { before: before && strip(before, 'tables'), after: after && strip(after, 'tables'),
      before_tables: before ? before.tables : null, changes_since_before: changes,
      incidents_since_before: before ? D.alerts.filter((a) => a.detected_at > before.started_at).reverse() : [] };
  });
  on('GET', '/api/recovery/jobs', () => D.recoveries.map((r) => strip(r, 'logs')));
  on('GET', '/api/recovery/jobs/(\\d+)', (m) => D.recoveries.find((r) => r.recovery_id === Number(m[1])) || fail(404, 'NOT_FOUND', 'Recovery job not found.'));
  on('POST', '/api/recovery/preview', (m, q, body) => makePreview(body.backup_id));
  on('GET', '/api/recovery/preview/(\\d+)/rows', (m, q) => previewRows(Number(m[1]), q.get('table'), q.get('kind') || 'insert'));
  on('POST', '/api/recovery/(\\d+)/cancel', (m) => { delete previews[m[1]]; return { recovery_id: Number(m[1]), status: 'CANCELLED' }; });

  on('GET', '/api/ai/status', () => ({ gemini_configured: false, model: null }));
  on('POST', '/api/ai/ask', (m, q, body) => ask(body.question));

  on('GET', '/api/alerts', (m, q) => {
    const st = q.get('status'); const sev = q.get('severity');
    const rows = D.alerts.filter((a) => (!st || a.status === st) && (!sev || a.severity === sev)).slice().reverse();
    const open = {};
    D.alerts.filter((a) => a.status === 'OPEN').forEach((a) => { open[a.severity] = (open[a.severity] || 0) + 1; });
    return { ...page(rows, q, 25), open_by_severity: open };
  });
  on('GET', '/api/anomaly/rules', () => ({ rules: D.rules, thresholds: D.thresholds }));
  on('GET', '/api/anomaly/stats', () => {
    const since = new Date(Date.now() - 86400000);
    return { changes_24h: changesAfter(fmtLocal(since)) };
  });
  on('GET', '/api/demo/status', () => ({ demo_mode: false }));   // incident simulator writes data: hidden in the static demo

  on('GET', '/api/audit', (m, q) => {
    const op = q.get('op'); const user = String(q.get('user') || '').toLowerCase(); const st = q.get('status');
    const from = norm(q.get('from')); const to = q.get('to') ? norm(q.get('to')).slice(0, 10) + 'T23:59:59' : '';
    const rows = D.audit.filter((a) => (!op || a.operation === op) && (!user || String(a.username || '').toLowerCase().includes(user))
      && (!st || a.status === st) && (!from || a.created_at >= from) && (!to || a.created_at <= to));
    return { ...page(rows, q, 50), operations: [...new Set(D.audit.map((a) => a.operation))].sort() };
  });

  on('GET', '/api/settings', () => ({
    settings: D.settings,
    environment: { oracle_dsn: 'none - Demo Mode (static sample data)', gemini_configured: false, gemini_model: 'gemini-2.5-flash',
      mail_provider: 'none', max_upload_mb: 20, demo_mode: true, fault_injection: '' },
    scheduler: { running: false },
  }));
  on('GET', '/api/settings/notifications', () => ({ provider: 'none (Demo Mode)', preferences: D.notification_prefs, recent: [] }));

  on('GET', '/api/datasets', () => D.files);
  on('GET', '/api/datasets/targets', () => D.import_targets);
  on('GET', '/api/datasets/(\\d+)/preview', (m) => D.file_previews[m[1]] || fail(404, 'NOT_FOUND', 'File not found.'));
  on('GET', '/api/datasets/imports', (m, q) => page(D.imports.slice().reverse(), q, 20));
  on('GET', '/api/datasets/imports/(\\d+)/records', (m, q) => {
    const imp = D.imports.find((i) => i.import_id === Number(m[1])) || fail(404, 'NOT_FOUND', 'Import not found.');
    return { table: imp.target_table, ...page(D.records[imp.target_table].filter((r) => r.SOURCE_IMPORT_ID === imp.import_id), q, 20) };
  });
  on('GET', '/api/datasets/imports/(\\d+)/errors', (m) => {
    const rows = (D.import_errors || {})[m[1]] || [];
    return { total: rows.length, rows, note: 'Rows with errors were skipped (mode VALID_ROWS_ONLY); every other row was imported.' };
  });
  // These read live Oracle state (dictionary views / dependent rows): not available without a database.
  on('GET', '/api/datasets/sample-schemas/status', unavailable);
  on('GET', '/api/datasets/imports/(\\d+)/revert-preview', unavailable);

  function handle(method, url, body) {
    const u = new URL(url, location.origin);
    const path = u.pathname.replace(/\/+$/, '');
    const isAuth = path.startsWith('/api/auth/') && path !== '/api/auth/me' && path !== '/api/auth/logout';
    if (!isAuth && !session()) fail(401, 'UNAUTHENTICATED', 'Please log in.');
    for (const [m, re, fn] of routes) {
      const match = m === method && path.match(re);
      if (match) return fn(match, u.searchParams, body || {});
    }
    if (method !== 'GET') unavailable();
    fail(404, 'HTTP_404', 'Not available in Demo Mode.');
  }

  /* ---------- fetch interception (only same-origin /api/ calls) ---------- */
  const realFetch = window.fetch.bind(window);
  window.fetch = async function (input, opts = {}) {
    const url = typeof input === 'string' ? input : input.url;
    const u = new URL(url, location.origin);
    if (u.origin !== location.origin || !u.pathname.startsWith('/api/')) return realFetch(input, opts);
    const method = (opts.method || 'GET').toUpperCase();
    let body = null;
    if (typeof opts.body === 'string') { try { body = JSON.parse(opts.body); } catch (e) { body = null; } }
    await new Promise((r) => setTimeout(r, 60));
    let status = 200; let payload;
    try {
      payload = { success: true, data: handle(method, url, body) };
    } catch (e) {
      if (!(e instanceof Fail)) { console.error(e); e = new Fail(500, 'INTERNAL_ERROR', 'Demo Mode error.'); }
      status = e.status;
      payload = { success: false, error: { code: e.code, message: e.message } };
    }
    return new Response(JSON.stringify(payload), { status, headers: { 'Content-Type': 'application/json' } });
  };

  /* ---------- visible labels ---------- */
  function decorate() {
    const banner = document.createElement('div');
    banner.id = 'demoBanner';
    banner.setAttribute('role', 'status');
    banner.style.cssText = 'position:fixed;left:50%;bottom:12px;transform:translateX(-50%);z-index:9999;max-width:calc(100% - 24px);'
      + 'background:rgba(245,158,11,.14);border:1px solid rgba(245,158,11,.55);color:#fde4b0;backdrop-filter:blur(6px);'
      + 'padding:7px 14px;border-radius:999px;font:500 .8rem/1.3 Inter,"Segoe UI",system-ui,sans-serif;text-align:center;pointer-events:none';
    banner.textContent = 'DEMO MODE · sample data from seed_small.sql · no live Oracle database · changes are disabled';
    document.body.appendChild(banner);
    document.body.style.paddingBottom = '48px';   // keep page content clear of the banner

    // Topbar status: say "demo data", never "Oracle connected"
    const fixStatus = () => {
      const el = document.getElementById('dbStatus');
      if (el && !el.dataset.demo) {
        el.dataset.demo = '1';
        el.innerHTML = '<span class="dot" style="background:#f59e0b;box-shadow:0 0 8px #f59e0b"></span> Demo data';
        el.title = 'Static demo: no live Oracle database';
      }
    };
    new MutationObserver(() => { const el = document.getElementById('dbStatus'); if (el && !el.textContent.includes('Demo')) { delete el.dataset.demo; fixStatus(); } })
      .observe(document.body, { childList: true, subtree: true, characterData: true });

    // Login page note
    const card = document.querySelector('.login-card .demo-creds');
    if (card) {
      const note = document.createElement('div');
      note.className = 'notice warn';
      note.style.marginTop = '10px';
      note.textContent = 'Online demo: pages show fictional sample data. Creating, editing, importing and restoring need the live Oracle database and are disabled here.';
      card.after(note);
    }

    // Plain links into the API (backup download) cannot work without a server.
    document.addEventListener('click', (e) => {
      const a = e.target.closest && e.target.closest('a[href^="/api/"]');
      if (!a) return;
      e.preventDefault();
      if (window.UI) window.UI.toast(UNAVAILABLE, 'warn', 6000);
    }, true);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', decorate); else decorate();
})();
