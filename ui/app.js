// Compliance review console. Vanilla JS, no dependencies.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const RULES = [
  ['R1', 'Prompts are model-agnostic and pass every model in the cascade'],
  ['R2', 'Prompt/threshold/rule changes ship with a golden-set regression result'],
  ['R3', 'Invalid model output is rejected and retried, never patched'],
  ['R4', 'Write tools are allowlisted and verifier-gated (read-only by default)'],
  ['R5', 'Routing thresholds live in config with auto/human/log bands'],
  ['R6', 'PII is masked before model calls; none in prompts or fixtures'],
  ['R7', 'Every decision writes a complete trace record'],
  ['R8', 'Every policy has a wired action-rate alarm'],
  ['R9', 'PR names the AI tool used and the human reviewer'],
  ['R10', 'Each policy has >= 50 golden cases covering every subclass'],
];
const VERDICT_TEXT = {
  pass: ['Pass', 'All ten rules passed and the review is recorded.'],
  changes_requested: ['Changes requested', 'The gate failed, so the LLM review did not run.'],
  pending_llm_review: ['Gate passed, awaiting LLM review', 'Run /compliance-review in Claude Code to add the review to this receipt.'],
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let llm = 'mock';
let current = null;
let busy = false;

async function api(path, opts) {
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw Object.assign(new Error(data.error || `HTTP ${res.status}`), { detail: data.detail });
  return data;
}

function showError(err) {
  const box = $('error');
  if (!err) { box.classList.add('hidden'); return; }
  box.innerHTML = `<strong>${esc(err.message)}</strong>${err.detail ? `<div class="note">${esc(err.detail)}</div>` : ''}`;
  box.classList.remove('hidden');
}

function setStep(id, cls, text) {
  const el = $(id);
  el.className = `step ${cls || ''}`;
  el.querySelector('.st').textContent = text;
}

function resetResult() {
  current = null;
  ['verdict', 'findingsCard', 'reviewCard', 'diffCard', 'receiptCard', 'prcard'].forEach((id) => $(id).classList.add('hidden'));
  setStep('s1', '', 'Waiting');
  setStep('s2', '', 'Runs only if the gate passes');
  setStep('s3', '', 'Written for every review');
  $('rules').innerHTML = RULES.map(([id, t]) =>
    `<div class="rule shown" id="rule-${id}"><span class="id">${id}</span><span class="tt">${esc(t)}</span><span class="pill wait">—</span></div>`).join('');
}

function showPr(pr, kind) {
  $('prkind').textContent = kind;
  const a = $('title');
  a.textContent = pr.title || 'Untitled change';
  if (pr.url) a.href = pr.url; else a.removeAttribute('href');
  $('prmeta').textContent = [pr.author && `by @${pr.author}`, pr.state].filter(Boolean).join(' · ');
  $('desc').textContent = pr.description || '(no description)';
  $('files').innerHTML = (pr.files || []).map((f) => `<span class="chip">${esc(f)}</span>`).join('');
  $('prcard').classList.remove('hidden');
}

async function runReview(payload, kind) {
  if (busy) return;
  busy = true;
  showError(null);
  resetResult();
  $('go').disabled = true;
  document.querySelectorAll('#prs .item').forEach((b) => { b.disabled = true; });
  setStep('s1', 'run', payload.url ? 'Fetching PR and checking out head…' : 'Running checks…');
  RULES.forEach(([id]) => $(`rule-${id}`).classList.remove('shown'));
  try {
    const receipt = await api('/api/review', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...payload, llm }),
    });
    showPr(receipt._pr || {}, kind);
    await render(receipt, true);
    loadReceipts();
  } catch (err) {
    resetResult();
    showError(err);
  } finally {
    busy = false;
    $('go').disabled = false;
    document.querySelectorAll('#prs .item').forEach((b) => { b.disabled = false; });
  }
}

async function render(receipt, animate) {
  current = receipt;
  const byRule = Object.fromEntries(receipt.checks.map((c) => [c.rule, c]));
  const failed = receipt.checks.filter((c) => c.status === 'fail');
  setStep('s1', 'run', 'Checking…');
  for (const [id, title] of RULES) {
    const c = byRule[id] || { status: 'skip', title };
    const el = $(`rule-${id}`);
    el.className = `rule ${c.status}`;
    el.innerHTML = `<span class="id">${id}</span><span class="tt">${esc(c.title || title)}`
      + `${c.status === 'fail' ? `<div class="note">${c.findings.length} finding${c.findings.length === 1 ? '' : 's'}</div>` : ''}`
      + `${c.status === 'skip' && c.note ? `<div class="note">${esc(c.note)}</div>` : ''}</span>`
      + `<span class="pill ${c.status}">${c.status.toUpperCase()}</span>`;
    if (animate) await sleep(110);
    el.classList.add('shown');
  }
  setStep('s1', failed.length ? 'fail' : 'pass',
    failed.length ? `${failed.length} rule${failed.length > 1 ? 's' : ''} failed: ${failed.map((c) => c.rule).join(', ')}` : 'All rules passed');
  if (animate) await sleep(250);

  // Findings
  const findings = failed.flatMap((c) => c.findings.map((f) => ({ ...f, rule: c.rule })));
  $('findings').innerHTML = findings.map((f, i) => `
    <div class="finding"><div class="loc"><strong>${f.rule}</strong> &nbsp;<a href="#anno-${i}" data-jump="${i}">${esc(f.file)}:${f.line}</a></div>
    <div>${esc(f.message)}</div><div class="fix">Fix: ${esc(f.fix)}</div></div>`).join('');
  $('findingsCard').classList.toggle('hidden', !findings.length);

  // LLM review
  const r = receipt.llm_review;
  if (!r) {
    setStep('s2', '', 'Pending: Claude reviews in Claude Code');
    $('review').innerHTML = '<p class="skipped">Gate passed. The review is left to Claude: run /compliance-review in Claude Code, and it records its comments in this receipt.</p>';
  } else if (r.skipped) {
    setStep('s2', 'skip', 'Skipped: gate failed');
    $('review').innerHTML = `<p class="skipped">Not run. ${esc(r.reason)}.</p>`;
  } else {
    setStep('s2', 'pass', `${r.comments.length} comment${r.comments.length === 1 ? '' : 's'}`);
    $('review').innerHTML = `<p class="hint">Reviewer: ${esc(r.reviewer)}</p>` + (r.comments.length ? r.comments.map((c) =>
      `<div class="comment"><span class="cat">${esc(c.category)}</span><span class="chip">${esc(c.file)}${c.line ? ':' + c.line : ''}</span><div>${esc(c.comment)}</div></div>`).join('')
      : '<p class="skipped">No comments.</p>');
  }
  $('reviewCard').classList.remove('hidden');
  if (animate) await sleep(250);

  // Verdict + receipt
  const [vt, vs] = VERDICT_TEXT[receipt.verdict] || [receipt.verdict, ''];
  $('verdict').className = `verdict ${receipt.verdict}`;
  $('verdict').innerHTML = `${esc(vt)} <small>${esc(vs)}</small>`;
  setStep('s3', 'pass', `review-${receipt.sha}.json`);
  $('receiptPath').textContent = `receipts/review-${receipt.sha}.json`;
  const clean = { ...receipt }; delete clean._pr;
  $('receiptJson').textContent = JSON.stringify(clean, null, 2);
  $('receiptCard').classList.remove('hidden');

  // Diff
  const diff = receipt._pr && receipt._pr.diff;
  if (diff) { $('diff').innerHTML = renderDiff(diff, findings); $('diffCard').classList.remove('hidden'); }
}

function renderDiff(text, findings) {
  const byLoc = {};
  findings.forEach((f, i) => { (byLoc[`${f.file}:${f.line}`] ||= []).push({ ...f, i }); });
  const out = [];
  let file = null; let oldN = 0; let newN = 0;
  for (const line of text.split('\n')) {
    const fm = line.match(/^diff --git a\/\S+ b\/(\S+)/);
    if (fm) { file = fm[1]; out.push(`<div class="dfile">${esc(file)}</div>`); continue; }
    if (/^(index |--- |\+\+\+ |new file|deleted file|similarity|rename )/.test(line)) continue;
    const hm = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hm) { oldN = +hm[1]; newN = +hm[2]; out.push(`<div class="dl hunk"><span></span><span></span><span>${esc(line)}</span></div>`); continue; }
    if (file === null || line === '\\ No newline at end of file') continue;
    let cls = ''; let o = ''; let n = '';
    if (line.startsWith('+')) { cls = 'add'; n = newN++; } else if (line.startsWith('-')) { cls = 'del'; o = oldN++; } else { o = oldN++; n = newN++; }
    const hits = n !== '' ? byLoc[`${file}:${n}`] : null;
    out.push(`<div class="dl ${cls}${hits ? ' hit' : ''}"><span>${o}</span><span>${n}</span><span>${esc(line)}</span></div>`);
    if (hits) {
      hits.forEach((f) => out.push(`<div class="anno" id="anno-${f.i}"><div class="finding"><div class="loc"><strong>${f.rule}</strong> ${esc(f.message)}</div><div class="fix">Fix: ${esc(f.fix)}</div></div></div>`));
      delete byLoc[`${file}:${n}`];
    }
  }
  const unplaced = Object.values(byLoc).flat();
  if (unplaced.length) {
    out.push('<div class="dfile">Findings outside the changed lines</div>');
    unplaced.forEach((f) => out.push(`<div class="anno" id="anno-${f.i}"><div class="finding"><div class="loc"><strong>${f.rule}</strong> ${esc(f.file)}:${f.line}: ${esc(f.message)}</div><div class="fix">Fix: ${esc(f.fix)}</div></div></div>`));
  }
  return out.join('');
}

async function loadPrs() {
  const prs = await api('/api/prs');
  $('prs').innerHTML = prs.map((p) =>
    `<button class="item" type="button" data-id="${esc(p.id)}"><span class="t">${esc(p.id.replace(/_pr_patch\.diff$/, '').replace(/\.diff$/, ''))} PR</span><span class="s">${esc(p.title)}</span></button>`).join('')
    || '<div class="empty">No sample PRs.</div>';
}

async function loadReceipts() {
  const rows = await api('/api/receipts');
  $('receipts').innerHTML = rows.map((r) => {
    const label = r.source.pr_url ? `${r.source.repo}#${r.source.pr}` : (r.source.patch || r.source.mode || '').replace(/^demo\//, '');
    const when = (r.generated_at || '').replace('T', ' ').slice(0, 16);
    const status = r.verdict === 'pass' ? 'pass' : r.verdict === 'changes_requested' ? `fail ${r.failed.join(' ')}` : 'gate passed';
    return `<button class="item" type="button" data-sha="${esc(r.sha)}"><span class="t">${esc(label)}</span><span class="s">${esc(status)} · ${esc(when)}</span></button>`;
  }).join('') || '<div class="empty">No reviews yet.</div>';
}

document.addEventListener('click', async (e) => {
  const llmBtn = e.target.closest('[data-llm]');
  if (llmBtn) {
    llm = llmBtn.dataset.llm;
    document.querySelectorAll('[data-llm]').forEach((b) => b.setAttribute('aria-pressed', String(b === llmBtn)));
    return;
  }
  const pr = e.target.closest('#prs .item');
  if (pr) {
    document.querySelectorAll('aside .item').forEach((b) => b.removeAttribute('aria-current'));
    pr.setAttribute('aria-current', 'true');
    runReview({ id: pr.dataset.id }, 'Sample PR (applied to the local sample-project)');
    return;
  }
  const rc = e.target.closest('#receipts .item');
  if (rc && !busy) {
    document.querySelectorAll('aside .item').forEach((b) => b.removeAttribute('aria-current'));
    rc.setAttribute('aria-current', 'true');
    showError(null); resetResult();
    try {
      const receipt = await api(`/api/receipt?sha=${encodeURIComponent(rc.dataset.sha)}`);
      const s = receipt.source || {};
      showPr({ title: s.pr_url ? `${s.repo}#${s.pr}` : (s.patch || 'Full scan'), url: s.pr_url, description: `Saved receipt from ${receipt.generated_at}.`, files: receipt.changed_files || [] }, 'Saved receipt');
      await render(receipt, false);
    } catch (err) { showError(err); }
    return;
  }
  const jump = e.target.closest('[data-jump]');
  if (jump) {
    const t = $(`anno-${jump.dataset.jump}`);
    if (t) { e.preventDefault(); t.scrollIntoView({ behavior: 'smooth', block: 'center' }); t.classList.remove('flash'); void t.offsetWidth; t.classList.add('flash'); }
  }
});

$('download').addEventListener('click', () => {
  if (!current) return;
  const clean = { ...current }; delete clean._pr;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(clean, null, 2)], { type: 'application/json' }));
  a.download = `review-${current.sha}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});

$('urlform').addEventListener('submit', (e) => {
  e.preventDefault();
  document.querySelectorAll('aside .item').forEach((b) => b.removeAttribute('aria-current'));
  runReview({ url: $('url').value.trim(), project: $('project').value.trim() }, 'GitHub pull request');
});

resetResult();
loadPrs().catch(showError);
loadReceipts().catch(() => {});
