#!/usr/bin/env python3
"""Generate the review artifact HTML by embedding review_subset.json into the template.

Project: ProseClean
Status: paused
Needs: stdlib only
"""

import json

with open('review_subset.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

data_json = json.dumps(data, ensure_ascii=False)

HTML_TEMPLATE = """<meta charset="utf-8">
<title>Prose-Clean Audit — Fabrication Review</title>
<style>
:root {
  --ink: #1c2430;
  --ink-dim: #5b6472;
  --paper: #e9e6dd;
  --paper-raised: #f5f3ec;
  --paper-sunken: #ddd9cd;
  --accent: #a8621f;
  --accent-ink: #ffffff;
  --ins: #3f6b4f;
  --ins-bg: #dde8de;
  --del: #9c3b2e;
  --del-bg: #f1ded9;
  --line: #cfc9ba;
  --sev-critical: #9c3b2e;
  --sev-high: #b5711f;
  --sev-medium: #8a7a2e;
  --focus: #2f6fb0;
}
@media (prefers-color-scheme: dark) {
  :root {
    --ink: #e8e4d8;
    --ink-dim: #a4a091;
    --paper: #15181d;
    --paper-raised: #1e2229;
    --paper-sunken: #0f1216;
    --accent: #d68a3d;
    --accent-ink: #17130a;
    --ins: #7bc192;
    --ins-bg: #1c2b21;
    --del: #e08e7d;
    --del-bg: #2e1c19;
    --line: #33383f;
    --sev-critical: #e08e7d;
    --sev-high: #d6a24e;
    --sev-medium: #c2b563;
    --focus: #6fa8dc;
  }
}
:root[data-theme="dark"] {
  --ink: #e8e4d8; --ink-dim: #a4a091; --paper: #15181d; --paper-raised: #1e2229;
  --paper-sunken: #0f1216; --accent: #d68a3d; --accent-ink: #17130a;
  --ins: #7bc192; --ins-bg: #1c2b21; --del: #e08e7d; --del-bg: #2e1c19;
  --line: #33383f; --sev-critical: #e08e7d; --sev-high: #d6a24e; --sev-medium: #c2b563;
  --focus: #6fa8dc;
}
:root[data-theme="light"] {
  --ink: #1c2430; --ink-dim: #5b6472; --paper: #e9e6dd; --paper-raised: #f5f3ec;
  --paper-sunken: #ddd9cd; --accent: #a8621f; --accent-ink: #ffffff;
  --ins: #3f6b4f; --ins-bg: #dde8de; --del: #9c3b2e; --del-bg: #f1ded9;
  --line: #cfc9ba; --sev-critical: #9c3b2e; --sev-high: #b5711f; --sev-medium: #8a7a2e;
  --focus: #2f6fb0;
}

* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  background: var(--paper);
  color: var(--ink);
  font-family: ui-monospace, "SF Mono", "Cascadia Code", "Roboto Mono", Consolas, monospace;
  font-size: 13px;
  line-height: 1.5;
}
.serif {
  font-family: Georgia, "Iowan Old Style", "Palatino Linotype", "Book Antiqua", serif;
}

.app { display: flex; flex-direction: column; height: 100vh; }

header.summary {
  position: sticky; top: 0; z-index: 10;
  background: var(--paper-raised);
  border-bottom: 1px solid var(--line);
  padding: 14px 20px;
  display: flex; flex-wrap: wrap; align-items: center; gap: 20px;
}
header.summary h1 {
  font-size: 15px; font-weight: 700; letter-spacing: 0.02em;
  margin: 0; color: var(--ink); text-transform: uppercase;
}
.stat { display: flex; flex-direction: column; gap: 2px; }
.stat .n { font-size: 20px; font-weight: 700; font-variant-numeric: tabular-nums; }
.stat .l { font-size: 10px; color: var(--ink-dim); text-transform: uppercase; letter-spacing: 0.06em; }
.legend { display: flex; gap: 14px; margin-left: auto; font-size: 11px; color: var(--ink-dim); align-items: center; }
.legend .sw { width: 10px; height: 10px; border-radius: 2px; display: inline-block; margin-right: 4px; vertical-align: -1px; }
.progress-track {
  width: 140px; height: 6px; background: var(--paper-sunken); border-radius: 3px; overflow: hidden;
}
.progress-fill { height: 100%; background: var(--accent); }

.body {
  flex: 1; display: flex; min-height: 0;
}

.list-pane {
  width: 420px; min-width: 320px; max-width: 46%;
  border-right: 1px solid var(--line);
  display: flex; flex-direction: column;
  background: var(--paper);
}
.controls {
  padding: 10px 14px; border-bottom: 1px solid var(--line);
  display: flex; gap: 8px; flex-wrap: wrap;
}
.controls input[type="search"] {
  flex: 1; min-width: 120px;
  background: var(--paper-raised); border: 1px solid var(--line); color: var(--ink);
  padding: 6px 9px; border-radius: 5px; font: inherit; font-size: 12px;
}
.controls select {
  background: var(--paper-raised); border: 1px solid var(--line); color: var(--ink);
  padding: 6px 8px; border-radius: 5px; font: inherit; font-size: 12px;
}
.controls input:focus, .controls select:focus, .row:focus-visible, button:focus-visible {
  outline: 2px solid var(--focus); outline-offset: 1px;
}

.rows { flex: 1; overflow-y: auto; }
.row {
  display: block; width: 100%; text-align: left;
  padding: 9px 14px 9px 12px;
  border-bottom: 1px solid var(--line);
  border-left: 3px solid transparent;
  background: none; cursor: pointer; color: var(--ink);
  font: inherit;
}
.row:hover { background: var(--paper-raised); }
.row.active { background: var(--paper-raised); }
.row.sev-critical { border-left-color: var(--sev-critical); }
.row.sev-high { border-left-color: var(--sev-high); }
.row.sev-medium { border-left-color: var(--sev-medium); }
.row.sev-flag { border-left-color: var(--ink-dim); }
.row-top { display: flex; justify-content: space-between; gap: 8px; font-size: 11.5px; }
.row-file { font-weight: 700; }
.row-sim { color: var(--ink-dim); font-variant-numeric: tabular-nums; }
.row-subject { color: var(--ink-dim); font-size: 11px; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.row.reviewed { opacity: 0.5; }
.row.reviewed .row-file::after { content: " ✓"; color: var(--ins); }

.detail-pane { flex: 1; overflow-y: auto; padding: 26px 40px; min-width: 0; }
.detail-empty { color: var(--ink-dim); padding: 40px; font-size: 13px; }

.detail-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 18px; flex-wrap: wrap; }
.detail-title { font-size: 15px; font-weight: 700; }
.detail-meta { color: var(--ink-dim); font-size: 11.5px; margin-top: 4px; }
.badge {
  display: inline-block; padding: 3px 8px; border-radius: 4px; font-size: 10.5px;
  font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em;
}
.badge.sev-critical { background: var(--del-bg); color: var(--sev-critical); }
.badge.sev-high { background: var(--del-bg); color: var(--sev-high); }
.badge.sev-medium { background: var(--ins-bg); color: var(--sev-medium); }

.mark-btn {
  background: var(--paper-raised); border: 1px solid var(--line); color: var(--ink);
  padding: 7px 12px; border-radius: 5px; font: inherit; font-size: 11.5px; cursor: pointer;
  white-space: nowrap;
}
.mark-btn:hover { border-color: var(--accent); }
.mark-btn.on { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); }

.flag-box {
  background: var(--del-bg); border: 1px solid var(--sev-critical);
  color: var(--ink); padding: 12px 14px; border-radius: 6px; margin: 14px 0;
  font-size: 12.5px; line-height: 1.5;
}
.flag-box b { color: var(--sev-critical); }

.section-label {
  font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--ink-dim);
  margin: 22px 0 8px;
}
.diff-box {
  background: var(--paper-raised); border: 1px solid var(--line); border-radius: 8px;
  padding: 18px 20px; font-size: 16px; line-height: 1.75; max-width: 68ch;
  white-space: pre-wrap;
}
.diff-box ins { text-decoration: underline; text-decoration-color: var(--ins); text-decoration-thickness: 2px; background: var(--ins-bg); color: var(--ink); text-decoration-skip-ink: none; }
.diff-box del { text-decoration: line-through; text-decoration-color: var(--del); background: var(--del-bg); color: var(--ink-dim); }

.plain-box {
  background: var(--paper-raised); border: 1px solid var(--line); border-radius: 8px;
  padding: 18px 20px; font-size: 16px; line-height: 1.75; max-width: 68ch; white-space: pre-wrap;
}

.diff-legend { font-size: 11px; color: var(--ink-dim); margin-top: 8px; }
.diff-legend ins, .diff-legend del { padding: 0 2px; border-radius: 2px; }

.empty-note { color: var(--ink-dim); font-style: italic; }

@media (max-width: 860px) {
  .body { flex-direction: column; }
  .list-pane { width: 100%; max-width: none; max-height: 42vh; border-right: none; border-bottom: 1px solid var(--line); }
  .detail-pane { padding: 20px; }
  .diff-box, .plain-box { max-width: 100%; }
}
</style>

<div class="app">
  <header class="summary">
    <h1>Prose-Clean Audit</h1>
    <div class="stat"><span class="n" id="stat-total">–</span><span class="l">In review set</span></div>
    <div class="stat"><span class="n" id="stat-critical">–</span><span class="l">Critical</span></div>
    <div class="stat"><span class="n" id="stat-reviewed">–</span><span class="l">Reviewed</span></div>
    <div class="progress-track"><div class="progress-fill" id="progress-fill" style="width:0%"></div></div>
    <div class="legend">
      <span><span class="sw" style="background:var(--sev-critical)"></span>Critical</span>
      <span><span class="sw" style="background:var(--sev-high)"></span>High</span>
      <span><span class="sw" style="background:var(--sev-medium)"></span>Medium</span>
      <span><span class="sw" style="background:var(--ink-dim)"></span>Flagged/missing</span>
    </div>
  </header>

  <div class="body">
    <div class="list-pane">
      <div class="controls">
        <input type="search" id="search" placeholder="Search filename or subject…" />
        <select id="sev-filter">
          <option value="all">All severities</option>
          <option value="sev-critical">Critical</option>
          <option value="sev-high">High</option>
          <option value="sev-medium">Medium</option>
          <option value="sev-flag">Flagged/missing</option>
        </select>
        <select id="review-filter">
          <option value="all">All</option>
          <option value="unreviewed">Unreviewed only</option>
          <option value="reviewed">Reviewed only</option>
        </select>
      </div>
      <div class="rows" id="rows"></div>
    </div>
    <div class="detail-pane" id="detail">
      <div class="detail-empty">Select an item on the left to review the diff.<br><br>Sorted by risk score — items most likely to contain fabricated or substantively altered content appear first. A severity stripe marks each row: red/rust = critical, amber = high, tan = medium, grey = flagged or missing output entirely.</div>
    </div>
  </div>
</div>

<script>
const DATA = __DATA_JSON__;

const REVIEWED_KEY = 'prose-audit-reviewed-v1';
function loadReviewed() {
  try { return new Set(JSON.parse(localStorage.getItem(REVIEWED_KEY) || '[]')); }
  catch (e) { return new Set(); }
}
function saveReviewed(set) {
  localStorage.setItem(REVIEWED_KEY, JSON.stringify([...set]));
}
let reviewed = loadReviewed();

function itemKey(d) {
  return d.file + '|' + d.kind + '|' + (d.comment_id || '');
}

function severity(d) {
  if (d.similarity === null) return 'sev-flag';
  if (d.risk >= 6) return 'sev-critical';
  if (d.risk >= 3) return 'sev-high';
  return 'sev-medium';
}

function fmtSim(d) {
  if (d.similarity === null) return d.flag && d.flag !== 'MISSING FROM OUTPUT' ? 'flagged' : 'missing';
  return d.similarity.toFixed(3);
}

// Word-level LCS diff -> array of {type: 'equal'|'ins'|'del', text}
function wordDiff(origText, cleanText) {
  const a = (origText || '').split(/(\\s+)/).filter(s => s.length);
  const b = (cleanText || '').split(/(\\s+)/).filter(s => s.length);
  const n = a.length, m = b.length;
  // LCS DP table (n,m up to ~a couple thousand tokens incl whitespace - fine)
  const dp = new Array(n + 1);
  for (let i = 0; i <= n; i++) dp[i] = new Uint16Array(m + 1);
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const ops = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) { ops.push(['eq', a[i]]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { ops.push(['del', a[i]]); i++; }
    else { ops.push(['ins', b[j]]); j++; }
  }
  while (i < n) { ops.push(['del', a[i]]); i++; }
  while (j < m) { ops.push(['ins', b[j]]); j++; }
  return ops;
}

function escapeHtml(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function renderDiffHtml(orig, clean) {
  if ((orig || '').trim() === '' && (clean || '').trim() === '') {
    return '<span class="empty-note">(both empty)</span>';
  }
  const ops = wordDiff(orig || '', clean || '');
  let html = '';
  let buf = '', bufType = null;
  function flush() {
    if (!buf) return;
    if (bufType === 'eq') html += escapeHtml(buf);
    else if (bufType === 'ins') html += '<ins>' + escapeHtml(buf) + '</ins>';
    else if (bufType === 'del') html += '<del>' + escapeHtml(buf) + '</del>';
    buf = '';
  }
  for (const [type, tok] of ops) {
    if (type !== bufType) { flush(); bufType = type; }
    buf += tok;
  }
  flush();
  return html || '<span class="empty-note">(no output)</span>';
}

function rowLabel(d) {
  if (d.kind === 'post') return d.file;
  return d.file + ' · comment ' + d.comment_id;
}

let currentKey = null;

function renderList() {
  const q = document.getElementById('search').value.trim().toLowerCase();
  const sevFilter = document.getElementById('sev-filter').value;
  const revFilter = document.getElementById('review-filter').value;
  const container = document.getElementById('rows');
  container.innerHTML = '';
  const frag = document.createDocumentFragment();

  let shown = 0;
  for (const d of DATA) {
    const key = itemKey(d);
    const sev = severity(d);
    if (sevFilter !== 'all' && sev !== sevFilter) continue;
    const isReviewed = reviewed.has(key);
    if (revFilter === 'reviewed' && !isReviewed) continue;
    if (revFilter === 'unreviewed' && isReviewed) continue;
    if (q && !(d.file.toLowerCase().includes(q) || (d.subject || '').toLowerCase().includes(q))) continue;

    shown++;
    const btn = document.createElement('button');
    btn.className = 'row ' + sev + (isReviewed ? ' reviewed' : '') + (key === currentKey ? ' active' : '');
    btn.dataset.key = key;
    btn.innerHTML =
      '<div class="row-top"><span class="row-file">' + escapeHtml(rowLabel(d)) +
      '</span><span class="row-sim">' + fmtSim(d) + '</span></div>' +
      '<div class="row-subject">' + escapeHtml(d.subject || (d.kind === 'comment' ? '(comment)' : '')) + '</div>';
    btn.addEventListener('click', () => selectItem(key));
    frag.appendChild(btn);
  }
  container.appendChild(frag);
  updateStats();
}

function updateStats() {
  document.getElementById('stat-total').textContent = DATA.length;
  const critical = DATA.filter(d => severity(d) === 'sev-critical').length;
  document.getElementById('stat-critical').textContent = critical;
  document.getElementById('stat-reviewed').textContent = reviewed.size;
  const pct = DATA.length ? Math.round((reviewed.size / DATA.length) * 100) : 0;
  document.getElementById('progress-fill').style.width = pct + '%';
}

function findByKey(key) {
  return DATA.find(d => itemKey(d) === key);
}

function selectItem(key) {
  currentKey = key;
  const d = findByKey(key);
  document.querySelectorAll('.row').forEach(r => r.classList.toggle('active', r.dataset.key === key));
  renderDetail(d);
}

function toggleReviewed(key) {
  if (reviewed.has(key)) reviewed.delete(key); else reviewed.add(key);
  saveReviewed(reviewed);
  renderList();
  const d = findByKey(key);
  if (d) renderDetail(d);
}

function renderDetail(d) {
  const key = itemKey(d);
  const sev = severity(d);
  const sevLabel = {'sev-critical': 'Critical', 'sev-high': 'High', 'sev-medium': 'Medium', 'sev-flag': 'Flagged / missing'}[sev];
  const isReviewed = reviewed.has(key);

  let html = '';
  html += '<div class="detail-head">';
  html += '<div><div class="detail-title">' + escapeHtml(rowLabel(d)) + '</div>';
  html += '<div class="detail-meta">' + escapeHtml(d.dir) + ' · ' + (d.subject ? escapeHtml(d.subject) + ' · ' : '') +
          d.orig_words + 'w → ' + d.clean_words + 'w' +
          (d.similarity !== null ? ' · similarity ' + d.similarity.toFixed(3) + ' · risk ' + d.risk.toFixed(2) : '') + '</div>';
  html += '<span class="badge ' + sev + '" style="margin-top:6px;display:inline-block;">' + sevLabel + '</span>';
  html += '</div>';
  html += '<button class="mark-btn' + (isReviewed ? ' on' : '') + '" id="mark-btn">' + (isReviewed ? '✓ Reviewed' : 'Mark reviewed') + '</button>';
  html += '</div>';

  if (d.flag && d.flag !== 'MISSING FROM OUTPUT') {
    html += '<div class="flag-box"><b>Model flag:</b> ' + escapeHtml(d.flag) + '</div>';
  }
  if (d.flag === 'MISSING FROM OUTPUT') {
    html += '<div class="flag-box"><b>Missing:</b> this comment has no clean_text or flag in the output at all.</div>';
  }

  if (d.clean !== null) {
    html += '<div class="section-label">Unified diff — original → clean_text</div>';
    html += '<div class="diff-box serif">' + renderDiffHtml(d.orig, d.clean) + '</div>';
    html += '<div class="diff-legend"><ins>underline/green = inserted</ins> &nbsp; <del>strikethrough/rust = deleted</del></div>';

    html += '<div class="section-label">Original (source)</div>';
    html += '<div class="plain-box serif">' + escapeHtml(d.orig || '(empty)') + '</div>';
  } else {
    html += '<div class="section-label">Original (source)</div>';
    html += '<div class="plain-box serif">' + escapeHtml(d.orig || '(empty)') + '</div>';
  }

  document.getElementById('detail').innerHTML = html;
  document.getElementById('mark-btn').addEventListener('click', () => toggleReviewed(key));
}

document.getElementById('search').addEventListener('input', renderList);
document.getElementById('sev-filter').addEventListener('change', renderList);
document.getElementById('review-filter').addEventListener('change', renderList);

renderList();
if (DATA.length) selectItem(itemKey(DATA[0]));
</script>
"""

html = HTML_TEMPLATE.replace('__DATA_JSON__', data_json)

with open('review_artifact.html', 'w', encoding='utf-8') as f:
    f.write(html)

print(f"Wrote review_artifact.html ({len(html)/1024:.0f} KB)")
