/* Shared UI helpers: escaping, formatting, toasts, modals, confirmations, tables, pagination. */
(function () {
  const esc = (v) => String(v === null || v === undefined ? '' : v)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  const STATUS = {
    ok: ['SUCCESS', 'VERIFIED', 'PASSED', 'PAID', 'ACTIVE', 'RESOLVED', 'COMPATIBLE', 'SENT', 'OK', 'GRADUATED', 'Y', 'LOGIN_OK'],
    warn: ['RUNNING', 'PENDING', 'UNVERIFIED', 'WARNING', 'ACKNOWLEDGED', 'PARTIAL', 'NEEDS_REVIEW', 'PREVIEWED', 'VALIDATED',
      'DRAFT', 'SKIPPED', 'IMPORTING', 'ON_LEAVE', 'SUSPENDED', 'EXPIRED', 'CANCELLED', 'REVERTED'],
    bad: ['FAILED', 'CORRUPTED', 'MISSING', 'VERIFY_FAILED', 'CRITICAL', 'ROLLED_BACK', 'INCOMPATIBLE', 'DENIED', 'OPEN',
      'DROPPED', 'REFUNDED', 'N'],
    info: ['INFO', 'MANUAL', 'SCHEDULED', 'PRE_RESTORE', 'PRE_IMPORT', 'IMPORTED', 'UPLOADED'],
  };

  function badgeClass(s) {
    const v = String(s || '').toUpperCase();
    for (const [cls, list] of Object.entries(STATUS)) if (list.includes(v)) return cls;
    return 'neutral';
  }

  const UI = {
    esc,
    badge(s, label) {
      if (s === null || s === undefined || s === '') return '<span class="muted">-</span>';
      return `<span class="badge ${badgeClass(s)}">${esc(label || s)}</span>`;
    },
    fmtDate(v) {
      if (!v) return '-';
      const d = new Date(v);
      if (isNaN(d)) return esc(v);
      return d.toLocaleString(undefined, { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' });
    },
    fmtDay(v) {
      if (!v) return '-';
      const d = new Date(v);
      return isNaN(d) ? esc(v) : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: '2-digit' });
    },
    fmtNum(v) { return v === null || v === undefined || v === '' ? '-' : Number(v).toLocaleString(); },
    fmtBytes(b) {
      if (b === null || b === undefined) return '-';
      const u = ['B', 'KB', 'MB', 'GB']; let i = 0; let n = Number(b);
      while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
      return `${n.toFixed(i ? 1 : 0)} ${u[i]}`;
    },
    fmtMs(ms) { if (ms === null || ms === undefined) return '-'; return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(2)} s`; },
    shortHash(h) { return h ? `<code title="${esc(h)}">${esc(h.slice(0, 12))}…</code>` : '-'; },

    toast(message, type = 'info', ms = 4500) {
      let box = document.getElementById('toasts');
      if (!box) { box = document.createElement('div'); box.id = 'toasts'; box.className = 'toasts'; document.body.appendChild(box); }
      const t = document.createElement('div');
      t.className = `toast ${type}`;
      t.textContent = message;
      box.appendChild(t);
      setTimeout(() => t.remove(), ms);
    },
    error(err, prefix) {
      const msg = (err && err.message) || String(err);
      UI.toast((prefix ? prefix + ': ' : '') + msg, 'error', 7000);
    },
    loading(el, text = 'Loading…') { el.innerHTML = `<div class="loading">${esc(text)}</div>`; },
    empty(el, text) { el.innerHTML = `<div class="empty">${esc(text)}</div>`; },
    errorBox(el, err) { el.innerHTML = `<div class="error-box">${esc((err && err.message) || err)}</div>`; },

    /* Run an async action while the button shows a spinner and is disabled. */
    async busy(btn, fn) {
      if (!btn) return fn();
      const html = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<span class="spin"></span>' + html;
      try { return await fn(); } finally { btn.disabled = false; btn.innerHTML = html; }
    },

    modal({ title, body, wide = false, actions = [] }) {
      const back = document.createElement('div');
      back.className = 'modal-backdrop';
      back.innerHTML = `<div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true">
        <div class="modal-head"><h3>${esc(title)}</h3><button class="close-x" aria-label="Close">&times;</button></div>
        <div class="modal-body"></div><div class="modal-foot"></div></div>`;
      const bodyEl = back.querySelector('.modal-body');
      if (typeof body === 'string') bodyEl.innerHTML = body; else if (body) bodyEl.appendChild(body);
      const foot = back.querySelector('.modal-foot');
      const close = () => { back.remove(); document.removeEventListener('keydown', onKey); };
      const onKey = (e) => { if (e.key === 'Escape') close(); };
      document.addEventListener('keydown', onKey);
      back.querySelector('.close-x').onclick = close;
      back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
      if (!actions.length) actions = [{ label: 'Close', onClick: close }];
      actions.forEach((a) => {
        const b = document.createElement('button');
        b.className = 'btn ' + (a.cls || '');
        b.textContent = a.label;
        b.onclick = () => a.onClick(close, b);
        foot.appendChild(b);
      });
      if (!foot.children.length) foot.remove();
      document.body.appendChild(back);
      return { close, el: back, body: bodyEl };
    },

    /* Confirmation dialog. Resolves to {password, text} or null when cancelled. */
    confirm({ title, message, confirmLabel = 'Confirm', danger = false, requireText = null, requirePassword = false }) {
      return new Promise((resolve) => {
        const wrap = document.createElement('div');
        wrap.innerHTML = `<p>${esc(message)}</p>
          ${requireText ? `<div class="field"><label>Type <code>${esc(requireText)}</code> to confirm</label><input class="c-text" autocomplete="off"></div>` : ''}
          ${requirePassword ? '<div class="field"><label>Your password</label><input class="c-pass" type="password" autocomplete="current-password"></div>' : ''}`;
        let done = false;
        const m = UI.modal({
          title, body: wrap, actions: [
            { label: 'Cancel', onClick: (close) => { done = true; close(); resolve(null); } },
            {
              label: confirmLabel, cls: danger ? 'danger solid' : 'primary', onClick: (close) => {
                const text = requireText ? wrap.querySelector('.c-text').value.trim() : null;
                const password = requirePassword ? wrap.querySelector('.c-pass').value : null;
                if (requireText && text !== requireText) { UI.toast(`Please type exactly: ${requireText}`, 'warn'); return; }
                if (requirePassword && !password) { UI.toast('Password is required', 'warn'); return; }
                done = true; close(); resolve({ text, password });
              },
            },
          ],
        });
        const obs = new MutationObserver(() => { if (!document.body.contains(m.el)) { obs.disconnect(); if (!done) resolve(null); } });
        obs.observe(document.body, { childList: true });
        const first = wrap.querySelector('input');
        if (first) setTimeout(() => first.focus(), 50);
      });
    },

    /* columns: [{key, label, render?(row), cls?, sort?, width?, tip?(row)}]
       opts: {empty, emptyHtml, sort, tableCls}. width (e.g. "8%") adds a <colgroup>;
       tip(row) sets the cell tooltip (full value when the cell is truncated). */
    table(columns, rows, opts = {}) {
      if (!rows || !rows.length) return opts.emptyHtml || `<div class="empty">${esc(opts.empty || 'No records found.')}</div>`;
      const cols = columns.some((c) => c.width)
        ? `<colgroup>${columns.map((c) => `<col${c.width ? ` style="width:${esc(c.width)}"` : ''}>`).join('')}</colgroup>` : '';
      const head = columns.map((c) => {
        const arrow = opts.sort && opts.sort.key === c.key ? (opts.sort.order === 'desc' ? ' ▼' : ' ▲') : '';
        return `<th class="${c.cls || ''} ${c.sort ? 'sortable' : ''}" data-key="${esc(c.key)}" title="${esc(c.label)}">${esc(c.label)}${arrow}</th>`;
      }).join('');
      const body = rows.map((r, i) => `<tr data-i="${i}">${columns.map((c) => {
        const tip = c.tip ? c.tip(r) : '';
        return `<td class="${c.cls || ''}"${tip ? ` title="${esc(tip)}"` : ''}>${c.render ? c.render(r) : esc(r[c.key] === null || r[c.key] === undefined ? '' : r[c.key])}</td>`;
      }).join('')}</tr>`).join('');
      return `<div class="table-wrap"><table class="${esc(opts.tableCls || '')}">${cols}<thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
    },

    pager(el, { page, size, total }, onPage) {
      const pages = Math.max(1, Math.ceil(total / size));
      el.innerHTML = `<div class="pager"><span>${UI.fmtNum(total)} record(s) · page ${page} of ${pages}</span>
        <span class="actions"><button class="btn sm" data-p="prev" ${page <= 1 ? 'disabled' : ''}>‹ Prev</button>
        <button class="btn sm" data-p="next" ${page >= pages ? 'disabled' : ''}>Next ›</button></span></div>`;
      el.querySelector('[data-p=prev]').onclick = () => onPage(page - 1);
      el.querySelector('[data-p=next]').onclick = () => onPage(page + 1);
    },

    tabs(container, onChange) {
      const tabs = container.querySelectorAll('.tab');
      tabs.forEach((t) => t.addEventListener('click', () => {
        tabs.forEach((x) => x.classList.toggle('active', x === t));
        onChange(t.dataset.tab);
      }));
    },

    param(name) { return new URLSearchParams(location.search).get(name); },
  };

  window.UI = UI;
})();
