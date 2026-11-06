(function () {
  const $ = (id) => document.getElementById(id);
  const C = Charts.COLORS;
  const OP = { I: 'inserts', U: 'updates', D: 'deletes' };

  const toLocalInput = (d) => {
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  const ms = (v) => new Date(v).getTime();

  function setRange(days) {
    const to = new Date(Date.now() + 60000);
    const from = new Date(to.getTime() - days * 86400000);
    $('from').value = toLocalInput(from);
    $('to').value = toLocalInput(to);
    load();
  }

  function snapColor(b) {
    if (b.status !== 'SUCCESS' || ['CORRUPTED', 'MISSING', 'VERIFY_FAILED'].includes(b.integrity_status)) return C.red;
    return b.integrity_status === 'VERIFIED' ? C.green : C.amber;
  }

  async function load() {
    try {
      const t = await API.get('/api/recovery/timeline' + API.qs({ from: $('from').value, to: $('to').value }));
      const backups = t.backups.map((b) => ({ x: ms(b.started_at), y: 3, b }));
      const alerts = t.alerts.map((a) => ({ x: ms(a.window_start || a.detected_at), y: 2, a }));
      const recs = t.recoveries.map((r) => ({ x: ms(r.started_at), y: 1, r }));
      Charts.draw('timelineChart', {
        type: 'scatter',
        data: {
          datasets: [
            { label: 'Snapshots', data: backups, pointRadius: 8, pointHoverRadius: 11, pointBackgroundColor: backups.map((p) => snapColor(p.b)) },
            { label: 'Alerts', data: alerts, pointStyle: 'triangle', pointRadius: 9,
              pointBackgroundColor: alerts.map((p) => (p.a.severity === 'CRITICAL' ? C.red : p.a.severity === 'WARNING' ? C.amber : C.blue)) },
            { label: 'Recoveries', data: recs, pointStyle: 'rectRot', pointRadius: 8, pointBackgroundColor: C.violet },
          ],
        },
        options: {
          scales: {
            x: { type: 'linear', min: ms($('from').value), max: ms($('to').value),
              ticks: { callback: (v) => new Date(v).toLocaleString(undefined, { month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' }), maxTicksLimit: 8 } },
            y: { min: 0.5, max: 3.5, ticks: { stepSize: 1, callback: (v) => ({ 1: 'Recoveries', 2: 'Alerts', 3: 'Snapshots' }[v] || '') } },
          },
          plugins: {
            legend: { position: 'bottom' },
            tooltip: {
              callbacks: {
                label: (ctx) => {
                  const p = ctx.raw;
                  if (p.b) return `Backup #${p.b.job_id} ${p.b.status} · ${p.b.integrity_status || '-'} · ${p.b.total_records || 0} rows · ${new Date(p.x).toLocaleString()}`;
                  if (p.a) return `Alert #${p.a.alert_id} ${p.a.rule_code} (${p.a.severity}) · ${p.a.title}`;
                  return `Recovery #${p.r.recovery_id} from backup #${p.r.source_job_id} · ${p.r.status}`;
                },
              },
            },
          },
          onClick: (evt, els, chart) => {
            const el = els[0];
            if (!el) return;
            const p = chart.data.datasets[el.datasetIndex].data[el.index];
            const when = p.b ? new Date(p.x + 1000) : new Date(p.x);
            $('ts').value = toLocalInput(when);
            inspect();
          },
        },
      });
      if (!t.backups.length) UI.toast('No snapshots in this range. Create a backup first.', 'warn');
    } catch (e) { UI.error(e, 'Timeline'); }
  }

  function snapCard(b, title) {
    if (!b) return `<div class="empty">${UI.esc(title)}: none</div>`;
    return `<div class="card" style="background:var(--bg-2)"><div class="card-head"><h3>${UI.esc(title)}: Backup #${b.job_id}</h3>${UI.badge(b.integrity_status)}</div>
      <dl class="kv"><dt>Timestamp</dt><dd>${UI.fmtDate(b.started_at)}</dd><dt>Type</dt><dd>${UI.badge(b.backup_type)}</dd>
      <dt>Records</dt><dd>${UI.fmtNum(b.total_records)}</dd><dt>Size</dt><dd>${UI.fmtBytes(b.file_size_bytes)}</dd></dl></div>`;
  }

  async function inspect() {
    if (!$('ts').value) { UI.toast('Choose a timestamp first', 'warn'); return; }
    UI.loading($('nearest'));
    try {
      const n = await API.get('/api/recovery/nearest' + API.qs({ ts: $('ts').value }));
      let html = snapCard(n.before, 'Nearest valid snapshot at or before');
      if (n.before && App.can('DBA')) {
        html += `<div class="actions section"><a class="btn primary" href="/recovery-preview.html?backup_id=${n.before.job_id}">Preview recovery to #${n.before.job_id} →</a></div>`;
      }
      if (n.before_tables) {
        html += '<div class="section">' + UI.table([{ key: 'table_name', label: 'Table' },
          { key: 'row_count', label: 'Rows in snapshot', cls: 'num', render: (r) => UI.fmtNum(r.row_count) }], n.before_tables) + '</div>';
      }
      html += '<div class="section">' + snapCard(n.after, 'Next snapshot after') + '</div>';
      $('nearest').innerHTML = html;

      if (n.changes_since_before) {
        const c = n.changes_since_before;
        $('changes').innerHTML = `<p>Since Backup #${n.before.job_id}: <span class="diff-plus">${UI.fmtNum(c.inserts)} inserts</span>,
          <span class="diff-change">${UI.fmtNum(c.updates)} updates</span>, <span class="diff-minus">${UI.fmtNum(c.deletes)} deletes</span>
          were logged. Restoring this snapshot would undo them (exact row counts appear in the Recovery Preview).</p>
          ${UI.table([{ key: 'table_name', label: 'Table' }, { key: 'operation', label: 'Operation', render: (r) => OP[r.operation] },
            { key: 'n', label: 'Rows', cls: 'num', render: (r) => UI.fmtNum(r.n) }], c.by_table, { empty: 'No changes since this snapshot.' })}
          <h3 class="section">Incidents after this snapshot</h3>
          ${UI.table([{ key: 'alert_id', label: 'Alert', render: (r) => '#' + r.alert_id }, { key: 'rule_code', label: 'Rule' },
            { key: 'severity', label: 'Severity', render: (r) => UI.badge(r.severity) }, { key: 'title', label: 'Title', cls: 'wrap' },
            { key: 'detected_at', label: 'Detected', render: (r) => UI.fmtDate(r.detected_at) }], n.incidents_since_before, { empty: 'No alerts since this snapshot.' })}`;
      } else {
        $('changes').innerHTML = '<div class="empty">No valid snapshot exists before this time.</div>';
      }
    } catch (e) { UI.errorBox($('nearest'), e); }
  }

  App.ready(() => {
    document.querySelectorAll('[data-range]').forEach((p) => p.onclick = () => setRange(Number(p.dataset.range)));
    $('applyRange').onclick = load;
    $('inspectBtn').onclick = inspect;
    $('ts').value = toLocalInput(new Date());
    setRange(7);
  });
})();
