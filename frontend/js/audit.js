(function () {
  const $ = (id) => document.getElementById(id);
  const state = { page: 1 };
  let opsLoaded = false;

  async function load() {
    UI.loading($('list'));
    try {
      const res = await API.get('/api/audit' + API.qs({ page: state.page, size: 50, op: $('op').value, user: $('user').value.trim(),
        status: $('status').value, from: $('from').value, to: $('to').value }));
      if (!opsLoaded) {
        $('op').innerHTML = '<option value="">All</option>' + res.operations.map((o) => `<option>${UI.esc(o)}</option>`).join('');
        opsLoaded = true;
      }
      $('list').innerHTML = UI.table([
        { key: 'audit_id', label: 'ID' },
        { key: 'created_at', label: 'Time', render: (r) => UI.fmtDate(r.created_at) },
        { key: 'username', label: 'User', render: (r) => UI.esc(r.username || 'system') },
        { key: 'operation', label: 'Operation', render: (r) => `<code>${UI.esc(r.operation)}</code>` },
        { key: 'target_table', label: 'Target', render: (r) => UI.esc([r.target_table, r.target_id].filter(Boolean).join(' #')) },
        { key: 'status', label: 'Status', render: (r) => UI.badge(r.status) },
        { key: 'affected_rows', label: 'Rows', cls: 'num', render: (r) => UI.fmtNum(r.affected_rows) },
        { key: 'duration_ms', label: 'Duration', cls: 'num', render: (r) => UI.fmtMs(r.duration_ms) },
        { key: 'ip_address', label: 'IP' },
        { key: 'details', label: 'Details', cls: 'wrap' },
      ], res.rows, { empty: 'No audit entries match the filter.' });
      UI.pager($('pager'), res, (p) => { state.page = p; load(); });
    } catch (e) { UI.errorBox($('list'), e); }
  }

  App.ready(() => {
    if (!App.can('DBA')) {
      $('list').innerHTML = '<div class="notice">Audit logs are visible to DBA and SUPER_ADMIN roles.</div>';
      return;
    }
    $('applyBtn').onclick = () => { state.page = 1; load(); };
    $('resetBtn').onclick = () => { ['op', 'user', 'status', 'from', 'to'].forEach((i) => { $(i).value = ''; }); state.page = 1; load(); };
    load();
  });
})();
