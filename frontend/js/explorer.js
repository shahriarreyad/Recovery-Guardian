(function () {
  const $ = (id) => document.getElementById(id);
  let meta = [];
  const state = { table: null, page: 1, size: 20, q: '', sort: null, order: 'asc' };

  const current = () => meta.find((t) => t.name === state.table);

  function cellValue(col, v) {
    if (v === null || v === undefined || v === '') return '<span class="muted">-</span>';
    if (col.type === 'date') return UI.esc(String(v).slice(0, 10));
    if (col.type === 'timestamp') return UI.fmtDate(v);
    if (col.type === 'enum' && ['STATUS'].includes(col.name)) return UI.badge(v);
    if (col.type === 'json') return `<code title="${UI.esc(v)}">${UI.esc(String(v).slice(0, 40))}${String(v).length > 40 ? '…' : ''}</code>`;
    return UI.esc(v);
  }

  async function load() {
    const t = current();
    UI.loading($('tableArea'));
    try {
      const res = await API.get(`/api/records/${t.name}` + API.qs({ page: state.page, size: state.size, q: state.q, sort: state.sort, order: state.order }));
      const cols = t.columns.filter((c) => !['CREATED_AT'].includes(c.name));
      const columns = cols.map((c) => ({ key: c.name, label: c.label || c.name.replace(/_/g, ' '), sort: true,
        cls: ['int', 'float'].includes(c.type) ? 'num' : '', render: (r) => cellValue(c, r[c.name]) }));
      if (App.can('DBA')) {
        columns.push({ key: '_a', label: 'Actions', render: (r) => `<span class="actions">
          <button class="btn sm" data-edit="${r[t.pk]}">Edit</button>
          <button class="btn sm danger" data-del="${r[t.pk]}">Delete</button></span>` });
      }
      $('tableArea').innerHTML = UI.table(columns, res.rows, { sort: { key: state.sort, order: state.order } });
      $('tableArea').querySelectorAll('th.sortable').forEach((th) => th.onclick = () => {
        const k = th.dataset.key;
        state.order = state.sort === k && state.order === 'asc' ? 'desc' : 'asc';
        state.sort = k; load();
      });
      $('tableArea').querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => openForm(Number(b.dataset.edit)));
      $('tableArea').querySelectorAll('[data-del]').forEach((b) => b.onclick = () => remove(Number(b.dataset.del)));
      UI.pager($('pager'), res, (p) => { state.page = p; load(); });
    } catch (e) {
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
    $('tableTabs').innerHTML = meta.map((t) => `<button class="tab ${t.name === state.table ? 'active' : ''}" data-tab="${t.name}">${UI.esc(t.label)}</button>`).join('');
    UI.tabs($('tableTabs'), (name) => {
      Object.assign(state, { table: name, page: 1, q: '', sort: null, order: 'asc' });
      $('search').value = '';
      $('addBtn').hidden = !App.can('DBA') || !current().allow_create;
      load();
    });
    $('addBtn').hidden = !App.can('DBA') || !current().allow_create;
    let timer;
    $('search').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => { state.q = $('search').value.trim(); state.page = 1; load(); }, 300); });
    $('pageSize').onchange = () => { state.size = Number($('pageSize').value); state.page = 1; load(); };
    $('reloadBtn').onclick = load;
    $('addBtn').onclick = () => openForm(null);
    load();
  });
})();
