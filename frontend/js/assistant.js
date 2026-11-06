(function () {
  const $ = (id) => document.getElementById(id);
  const QUESTIONS = [
    'Which backup was the latest successful backup?',
    'What happened before the suspicious deletion?',
    'Which verified snapshot is suitable for recovery?',
    'How many records could be affected?',
    'Why did the last backup fail?',
    'Summarize the recent database activity.',
    'Explain the safest recovery options.',
    'How many student records were imported?',
    'Summarize the last dataset import.',
  ];

  function add(html, who) {
    const div = document.createElement('div');
    div.className = `msg ${who}`;
    div.innerHTML = html;
    $('chat').appendChild(div);
    $('chat').scrollTop = $('chat').scrollHeight;
    return div;
  }

  function renderAnswer(r) {
    const rec = r.recommendation || {};
    const recHtml = rec.backup_id ? `<div class="rec-box"><b>Recommended recovery point: Backup #${rec.backup_id}</b>
        ${UI.badge(rec.validated ? 'VERIFIED' : 'UNVERIFIED', rec.source === 'ai_validated' ? 'AI suggestion validated' : 'Backend rule')}
        <div class="muted" style="margin-top:4px">${UI.esc(rec.reason)}</div>
        ${App.can('DBA') ? `<div class="actions section"><a class="btn sm primary" href="/recovery-preview.html?backup_id=${rec.backup_id}">Open Recovery Preview →</a></div>` : ''}</div>`
      : (rec.reason ? `<div class="rec-box muted">${UI.esc(rec.reason)}</div>` : '');
    return `<div style="white-space:pre-wrap">${UI.esc(r.answer)}</div>${recHtml}
      <div class="meta">${r.mode === 'gemini' ? 'Gemini' : 'Offline rule-based fallback'}${r.ai_error ? ` (Gemini error: ${UI.esc(r.ai_error)})` : ''}
      · confidence ${UI.esc(r.confidence)} · ${UI.esc(r.disclaimer)}</div>`;
  }

  async function ask(q) {
    q = (q || '').trim();
    if (!q) return;
    add(UI.esc(q), 'user');
    $('question').value = '';
    const pending = add('<span class="loading" style="padding:0">Thinking…</span>', 'bot');
    await UI.busy($('askBtn'), async () => {
      try {
        const r = await API.post('/api/ai/ask', { question: q });
        pending.innerHTML = renderAnswer(r);
      } catch (e) {
        pending.innerHTML = `<span class="diff-minus">${UI.esc(e.message)}</span>`;
      }
    });
  }

  App.ready(async () => {
    $('chips').innerHTML = QUESTIONS.map((q) => `<span class="pill">${UI.esc(q)}</span>`).join('');
    $('chips').querySelectorAll('.pill').forEach((p) => p.onclick = () => ask(p.textContent));
    $('askForm').addEventListener('submit', (e) => { e.preventDefault(); ask($('question').value); });
    try {
      const s = await API.get('/api/ai/status');
      $('mode').innerHTML = s.gemini_configured ? UI.badge('ACTIVE', 'Gemini connected') : UI.badge('PENDING', 'Fallback mode (no API key)');
    } catch (e) { /* status is informational */ }
  });
})();
