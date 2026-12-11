(function () {
  const $ = (id) => document.getElementById(id);
  let meta = [];
  const state = { table: null, page: 1, size: 20, q: '', field: '', sort: null, order: 'asc' };
  let requestSeq = 0;   // ignore responses that arrive after a newer request

  const current = () => meta.find((t) => t.name === state.table);
  const labelOf = (c) => c.label || c.name.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (s) => s.toUpperCase());
  const pad = (n) => String(n).padStart(2, '0');

  function compactTs(v) {
    const d = new Date(v);
    if (isNaN(d)) return String(v);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function plain(col, v) {
    if (v === null || v === undefined || v === '') return '';
    if (col.type === 'date') return String(v).slice(0, 10);
    if (col.type === 'timestamp') return compactTs(v);
    return String(v);
  }

  function cellValue(col, v) {
    if (v === null || v === undefined || v === '') return '<span class="muted">-</span>';
    if (col.type === 'enum' && ['STATUS'].includes(col.name)) return UI.badge(v);
    if (col.type === 'json') return `<code>${UI.esc(v)}</code>`;
    return UI.esc(plain(col, v));
  }

  /* Relative column widths so the whole table fits the content width (table-layout: fixed).
     Long values are truncated with an ellipsis and shown in full in the tooltip. */
  function typeWeight(t, c) {
    if (c.name === t.pk) return 6.5;          // ids are never truncated (up to 6 digits)
    if (c.type === 'int') return c.fk ? 6.5 : 5.5;
    if (c.type === 'float') return c.max !== null && c.max !== undefined && c.max >= 1000 ? 8.5 : 6;  // money vs GPA
    if (c.type === 'date') return 8;
    if (c.type === 'timestamp') return 8.5;
    if (c.type === 'json') return 13;
    if (c.type === 'enum') {   // wide enough for the longest value (badges included), capped
      const longest = Math.max(...(c.choices || ['']).map((s) => s.length));
      return Math.min(12, Math.max(5, longest * 0.8 + 2.6));
    }
    const n = c.max_len || 30;
    return n <= 12 ? 8 : n <= 20 ? 10 : n <= 50 ? 11 : n <= 100 ? 12.5 : 15;
  }

  // never narrower than the longest word of its header, so headers wrap but are not clipped
  function weight(t, c) {
    const longestWord = Math.max(...labelOf(c).split(/\s+/).map((w) => w.length));
    return Math.max(typeWeight(t, c), longestWord * 0.76 + 1.4);
  }

  function searchableColumns(t) {
    return t.columns.filter((c) => !['json', 'timestamp'].includes(c.type));
  }

  function renderSearchOptions() {
    const t = current();
    $('searchField').innerHTML = '<option value="">All fields</option>'
      + searchableColumns(t).map((c) => `<option value="${c.name}">${UI.esc(labelOf(c))}</option>`).join('');
    $('searchField').value = state.field;
    renderHint();
  }

  function renderHint() {
    const t = current();
    const byName = Object.fromEntries(t.columns.map((c) => [c.name, c]));
    const names = (list) => list.map((n) => labelOf(byName[n])).join(', ');
    if (state.field) {
      const c = byName[state.field];
      $('searchHint').textContent = ['int', 'float'].includes(c.type)
        ? `Searching ${labelOf(c)} for an exact number.` : `Searching ${labelOf(c)} (contains, case-insensitive).`;
    } else {
      $('searchHint').textContent = `Searches ${names(t.search_columns)}`
        + ` · a whole number also matches ${names(t.id_columns)}.`;
    }
    $('clearSearch').hidden = !$('search').value;
  }

  function syncUrl() {
    const p = new URLSearchParams({ table: state.table });
    if (state.q) p.set('q', state.q);
    if (state.field) p.set('field', state.field);
    history.replaceState(null, '', `${location.pathname}?${p}`);
  }

  function clearSearch() {
    $('search').value = '';
    state.q = '';
    state.page = 1;
    renderHint();
    load();
    $('search').focus();
  }

  async function load() {
    const t = current();
    const seq = ++requestSeq;
    syncUrl();
    UI.loading($('tableArea'));
    try {
      const res = await API.get(`/api/records/${t.name}` + API.qs({ page: state.page, size: state.size, q: state.q,
        field: state.q ? state.field : '', sort: state.sort, order: state.order }));
      if (seq !== requestSeq) return;
      const cols = t.columns.filter((c) => !['CREATED_AT'].includes(c.name));
      const weights = cols.map((c) => weight(t, c));
      const actionsW = App.can('DBA') ? 11 : 0;
      const total = weights.reduce((a, b) => a + b, 0) + actionsW;
      const pct = (w) => `${((w / total) * 100).toFixed(2)}%`;
      const columns = cols.map((c, i) => ({ key: c.name, label: labelOf(c), sort: true, width: pct(weights[i]),
        cls: ['int', 'float'].includes(c.type) ? 'num' : (c.type === 'timestamp' ? 'ts' : ''),
        tip: (r) => plain(c, r[c.name]), render: (r) => cellValue(c, r[c.name]) }));
      if (actionsW) {
        columns.push({ key: '_a', label: 'Actions', width: pct(actionsW), cls: 'act', render: (r) => `<div class="row-actions">
          <button class="btn xs" data-edit="${r[t.pk]}" title="Edit ${UI.esc(t.label)} #${r[t.pk]}">Edit</button>
          <button class="btn xs danger" data-del="${r[t.pk]}" title="Delete ${UI.esc(t.label)} #${r[t.pk]}">Delete</button></div>` });
      }
      const emptyHtml = state.q
        ? `<div class="empty">No records found for “<b>${UI.esc(state.q)}</b>”${state.field ? ` in ${UI.esc(labelOf(t.columns.find((c) => c.name === state.field)))}` : ''}.
            <div class="section"><button class="btn sm" id="emptyClear">Clear search</button></div></div>`
        : '<div class="empty">No records found. This table is empty.</div>';
      $('tableArea').innerHTML = UI.table(columns, res.rows, { sort: { key: state.sort, order: state.order }, tableCls: 'table-fit', emptyHtml });
      const emptyClear = document.getElementById('emptyClear');
      if (emptyClear) emptyClear.onclick = clearSearch;
      $('tableArea').querySelectorAll('th.sortable').forEach((th) => th.onclick = () => {
        const k = th.dataset.key;
        state.order = state.sort === k && state.order === 'asc' ? 'desc' : 'asc';
        state.sort = k; load();
      });
      $('tableArea').querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => openForm(Number(b.dataset.edit)));
      $('tableArea').querySelectorAll('[data-del]').forEach((b) => b.onclick = () => remove(Number(b.dataset.del)));
      if (res.rows.length || res.total) {
        UI.pager($('pager'), res, (p) => { state.page = p; load(); });
        if (state.q) $('pager').querySelector('.pager span').insertAdjacentHTML('beforeend', ` · matching “${UI.esc(state.q)}”`);
      } else $('pager').innerHTML = '';
    } catch (e) {
      if (seq !== requestSeq) return;
      UI.errorBox($('tableArea'), e);
      $('pager').innerHTML = '';
    }
  }

  function inputFor(col, value) {
    const v = value === null || value === undefined ? '' : value;
    const req = col.required ? 'required' : '';
    const id = `f_${col.name}`;
    if (col.type === 'enum') {
      return `<select id="${id}" ${req}>${col.required ? '' : '<option value="">—</option>'}${col.choices.map((ch) =>
        `<option ${String(v) === ch ? 'selected' : ''}>${UI.esc(ch)}</option>`).join('')}</select>`;
    }
    if (col.type === 'date') return `<input id="${id}" type="date" value="${UI.esc(String(v).slice(0, 10))}" ${req}>`;
    if (col.type === 'json') return `<textarea id="${id}">${UI.esc(v)}</textarea>`;
    if (col.fk) return `<input id="${id}" type="number" value="${UI.esc(v)}" list="dl_${col.name}" ${req} placeholder="Type to search ${UI.esc(col.fk)}"><datalist id="dl_${col.name}"></datalist>`;
    if (col.type === 'int' || col.type === 'float') {
      return `<input id="${id}" type="number" step="${col.type === 'int' ? '1' : 'any'}" value="${UI.esc(v)}" ${col.min !== null ? `min="${col.min}"` : ''} ${col.max !== null ? `max="${col.max}"` : ''} ${req}>`;
    }
    return `<input id="${id}" value="${UI.esc(v)}" ${col.max_len ? `maxlength="${col.max_len}"` : ''} ${req}>`;
  }

  async function fillLookup(col, input, q) {
    try {
      const rows = await API.get(`/api/lookups/${col.fk}` + API.qs({ q, limit: 30 }));
      const dl = document.getElementById(`dl_${col.name}`);
      dl.innerHTML = rows.map((r) => `<option value="${r.id}">${UI.esc(r.label)}</option>`).join('');
    } catch (e) { /* lookup is a convenience only */ }
  }

  async function openForm(pk) {
    const t = current();
    let row = {};
    if (pk) {
      try { row = await API.get(`/api/records/${t.name}/${pk}`); } catch (e) { UI.error(e); return; }
    }
    const editable = t.columns.filter((c) => !c.readonly);
    const form = document.createElement('form');
    form.className = 'form-grid';
    form.innerHTML = editable.map((c) => `<div class="field"><label for="f_${c.name}">${UI.esc(c.label || c.name.replace(/_/g, ' '))}${c.required ? ' *' : ''}</label>
      ${inputFor(c, row[c.name])}<div class="err" data-err="${c.name}"></div></div>`).join('');
    editable.filter((c) => c.fk).forEach((c) => {
      const input = form.querySelector(`#f_${c.name}`);
      let timer;
      fillLookup(c, input, '');
      input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => fillLookup(c, input, input.value), 250); });
    });
    form.addEventListener('submit', (e) => e.preventDefault());
    UI.modal({
      title: pk ? `Edit ${t.label} #${pk}` : `Add ${t.label}`, body: form, wide: true,
      actions: [
        { label: 'Cancel', onClick: (close) => close() },
        {
          label: pk ? 'Save changes' : 'Create', cls: 'primary', onClick: (close, btn) => UI.busy(btn, async () => {
            form.querySelectorAll('.err').forEach((e) => { e.textContent = ''; });
            const data = {};
            editable.forEach((c) => { data[c.name] = form.querySelector(`#f_${c.name}`).value; });
            try {
              if (pk) await API.put(`/api/records/${t.name}/${pk}`, data);
              else await API.post(`/api/records/${t.name}`, data);
              UI.toast(pk ? 'Record updated' : 'Record created', 'success');
              close(); load();
            } catch (e) {
              const fields = (e.detail && e.detail.fields) || {};
              Object.entries(fields).forEach(([k, msg]) => {
                const el = form.querySelector(`[data-err="${k}"]`);
                if (el) el.textContent = msg;
              });
              UI.error(e);
            }
          }),
        },
      ],
    });
  }

  async function remove(pk) {
    const t = current();
    const ok = await UI.confirm({ title: `Delete ${t.label} #${pk}?`, danger: true, confirmLabel: 'Delete',
      message: 'This permanently deletes the record. It is logged and can only be recovered from a snapshot backup.' });
    if (!ok) return;
    try {
      await API.del(`/api/records/${t.name}/${pk}`);
      UI.toast('Record deleted', 'success');
      load();
    } catch (e) { UI.error(e, 'Delete blocked'); }
  }

  App.ready(async () => {
    try { meta = await API.get('/api/records/meta'); } catch (e) { UI.errorBox($('tableArea'), e); return; }
    const initial = (UI.param('table') || 'STUDENTS').toUpperCase();
    state.table = meta.some((t) => t.name === initial) ? initial : meta[0].name;
    state.q = (UI.param('q') || '').trim();
    const f = (UI.param('field') || '').toUpperCase();
    state.field = searchableColumns(current()).some((c) => c.name === f) ? f : '';
    $('search').value = state.q;
    $('tableTabs').innerHTML = meta.map((t) => `<button class="tab ${t.name === state.table ? 'active' : ''}" data-tab="${t.name}">${UI.esc(t.label)}</button>`).join('');
    UI.tabs($('tableTabs'), (name) => {
      Object.assign(state, { table: name, page: 1, q: '', field: '', sort: null, order: 'asc' });
      $('search').value = '';
      $('addBtn').hidden = !App.can('DBA') || !current().allow_create;
      renderSearchOptions();
      load();
    });
    $('addBtn').hidden = !App.can('DBA') || !current().allow_create;
    renderSearchOptions();
    let timer;
    const runSearch = () => { clearTimeout(timer); state.q = $('search').value.trim(); state.page = 1; load(); };
    $('search').addEventListener('input', () => { renderHint(); clearTimeout(timer); timer = setTimeout(runSearch, 300); });
    $('search').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); runSearch(); }
      if (e.key === 'Escape' && $('search').value) { e.preventDefault(); clearSearch(); }
    });
    // type="search" inputs have a native clear (x) in some browsers; treat it like ours
    $('search').addEventListener('search', () => { if (!$('search').value && state.q) clearSearch(); });
    $('clearSearch').onclick = clearSearch;
    $('searchField').onchange = () => { state.field = $('searchField').value; state.page = 1; renderHint(); if (state.q) load(); };
    $('pageSize').onchange = () => { state.size = Number($('pageSize').value); state.page = 1; load(); };
    $('reloadBtn').onclick = load;
    $('addBtn').onclick = () => openForm(null);
    load();
  });
})();
