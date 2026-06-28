"""Serves the SPA HTML shell. Auth-gated: redirects to login if not authenticated."""
from flask import Blueprint, Response, jsonify, render_template_string
from flask_login import current_user

views_bp = Blueprint("views", __name__)

# All SPA routes serve the same HTML shell
@views_bp.route("/")
@views_bp.route("/notebook")
@views_bp.route("/review")
@views_bp.route("/palace")
@views_bp.route("/shadow")
@views_bp.route("/mobile")
@views_bp.route("/login")
@views_bp.route("/register")
def index():
    return render_template_string(HTML)


@views_bp.route("/m")
def mobile_capture():
    return render_template_string(MOBILE_HTML)


@views_bp.route("/mobile/manifest.json")
def mobile_manifest():
    return jsonify({
        "name": "VocabLens Mobile",
        "short_name": "VocabLens",
        "start_url": "/m",
        "display": "standalone",
        "background_color": "#F6F4F1",
        "theme_color": "#8B7E74",
        "icons": [],
    })


@views_bp.route("/mobile/sw.js")
def mobile_service_worker():
    js = """
const CACHE = 'vocablens-mobile-v1';
const SHELL = ['/m', '/mobile/manifest.json'];
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)));
  self.skipWaiting();
});
self.addEventListener('activate', event => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET') return;
  if (url.pathname === '/m' || url.pathname === '/mobile/manifest.json') {
    event.respondWith(fetch(event.request).then(response => {
      const copy = response.clone();
      caches.open(CACHE).then(cache => cache.put(event.request, copy));
      return response;
    }).catch(() => caches.match(event.request).then(found => found || caches.match('/m'))));
  }
});
"""
    return Response(js, mimetype="application/javascript")


# ──────────────────────────────────────────────────────────────────────────────
# Lightweight mobile/PWA capture surface. Keeps an offline queue in localStorage
# and syncs once the user is online and authenticated.
# ──────────────────────────────────────────────────────────────────────────────

MOBILE_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VocabLens Mobile</title>
<link rel="manifest" href="/mobile/manifest.json">
<style>
  * { box-sizing: border-box; }
  body { margin: 0; padding: 18px; font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
         background: #F6F4F1; color: #3A3632; line-height: 1.5; }
  h1 { font-size: 24px; margin: 4px 0 2px; }
  .sub { color: #8B7E74; font-size: 13px; margin-bottom: 16px; }
  .status { background: #fff; border: 1px solid #E6E2DC; border-radius: 12px; padding: 10px 12px;
            font-size: 13px; color: #8B7E74; margin-bottom: 14px; }
  .panel { background: #fff; border: 1px solid #E6E2DC; border-radius: 14px; padding: 14px; margin-bottom: 14px; }
  h2 { font-size: 15px; margin: 0 0 10px; color: #8B7E74; }
  input, textarea { width: 100%; border: 1.5px solid #E6E2DC; border-radius: 10px; padding: 12px;
                    font-size: 16px; background: #F6F4F1; color: #3A3632; outline: none; }
  textarea { min-height: 118px; resize: vertical; }
  button { margin-top: 10px; border: none; border-radius: 10px; background: #8B7E74;
           color: #fff; padding: 11px 14px; font-size: 15px; font-weight: 650; }
  button.secondary { background: #8FA89A; }
  button.ghost { background: #EFECE8; color: #3A3632; }
  .msg { min-height: 20px; margin-top: 8px; color: #8B7E74; font-size: 13px; }
  .result { margin-top: 12px; font-size: 14px; }
  .login { color: #8B7E74; font-weight: 700; }
</style>
</head>
<body>
  <h1>VocabLens Mobile</h1>
  <div class="sub">Capture now. Sync to your cloud notebook when online.</div>
  <div class="status" id="status">Checking account...</div>

  <div class="panel">
    <h2>Word</h2>
    <input id="word" placeholder="e.g. serendipity" autocapitalize="none">
    <button onclick="saveWord()">Save Word</button>
    <div class="msg" id="wordMsg"></div>
  </div>

  <div class="panel">
    <h2>Phrase or Sentence</h2>
    <textarea id="sentence" placeholder="Paste a phrase or sentence..."></textarea>
    <button onclick="saveSentence()">Save Phrase/Sentence</button>
    <div class="msg" id="sentMsg"></div>
  </div>

  <div class="panel">
    <h2>Paragraph Analysis</h2>
    <textarea id="paragraph" placeholder="Paste a paragraph..."></textarea>
    <button class="secondary" onclick="analyzeParagraph()">Analyze</button>
    <div class="msg" id="paraMsg"></div>
    <div class="result" id="result"></div>
  </div>

  <button class="ghost" onclick="syncQueue()">Sync queued captures</button>

<script>
const QUEUE_KEY = 'vl_mobile_queue_v1';
let currentUser = null;

function queue() {
  try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); }
  catch { return []; }
}
function setQueue(items) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(items));
  updateStatus();
}
function enqueue(type, payload) {
  const items = queue();
  items.push({ id: String(Date.now()) + Math.random().toString(16).slice(2), type, payload, created_at: new Date().toISOString() });
  setQueue(items);
}
function esc(s) {
  const d = document.createElement('div');
  d.textContent = s == null ? '' : String(s);
  return d.innerHTML;
}
function wordCount(s) {
  return ((s || '').match(/[A-Za-z]+(?:'[A-Za-z]+)?/g) || []).length;
}
function renderAnalysis(text) {
  return esc(text || '')
    .replace(/^## (.+)$/gm, '<h3>$1</h3>')
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
    .replace(/\n/g, '<br>');
}
async function updateStatus() {
  const count = queue().length;
  const status = document.getElementById('status');
  const name = currentUser ? esc(currentUser.username) : 'not logged in';
  status.innerHTML = `${navigator.onLine ? 'Online' : 'Offline'} · ${name} · ${count} queued`
    + (!currentUser ? ` · <a class="login" href="/login">log in</a>` : '');
}
async function checkAuth() {
  try {
    const res = await fetch('/api/auth/me', { credentials: 'include' });
    const data = await res.json();
    currentUser = data.user;
  } catch {
    currentUser = null;
  }
  updateStatus();
  if (currentUser && navigator.onLine) syncQueue();
}
async function syncQueue() {
  const items = queue();
  if (!items.length) { updateStatus(); return; }
  if (!navigator.onLine) { updateStatus(); return; }
  try {
    const res = await fetch('/api/mobile/sync', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      credentials: 'include',
      body: JSON.stringify({ items }),
    });
    if (res.status === 401) {
      currentUser = null;
      updateStatus();
      return;
    }
    const data = await res.json();
    const done = new Set((data.results || []).filter(r => r.ok).map(r => r.id));
    setQueue(items.filter(item => !done.has(item.id)));
  } catch {
    updateStatus();
  }
}
async function saveWord() {
  const el = document.getElementById('word');
  const msg = document.getElementById('wordMsg');
  const word = el.value.trim();
  if (!word) return;
  enqueue('word', { word });
  el.value = '';
  msg.textContent = 'Queued.';
  await syncQueue();
}
async function saveSentence() {
  const el = document.getElementById('sentence');
  const msg = document.getElementById('sentMsg');
  const text = el.value.trim();
  if (!text) return;
  const structure = wordCount(text) <= 6 && !/[.!?]$/.test(text) ? 'Captured phrase (mobile cloud)' : 'Captured sentence (mobile cloud)';
  enqueue('sentence', { text, structure, context: 'Mobile' });
  el.value = '';
  msg.textContent = 'Queued.';
  await syncQueue();
}
async function analyzeParagraph() {
  const el = document.getElementById('paragraph');
  const msg = document.getElementById('paraMsg');
  const out = document.getElementById('result');
  const text = el.value.trim();
  if (!text) return;
  if (!navigator.onLine || !currentUser) {
    enqueue('paragraph', { text });
    el.value = '';
    msg.textContent = 'Queued for analysis.';
    return;
  }
  msg.textContent = 'Analyzing...';
  out.innerHTML = '';
  try {
    const res = await fetch('/api/analyze-paragraph', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      credentials: 'include',
      body: JSON.stringify({ text }),
    });
    if (res.status === 401) {
      enqueue('paragraph', { text });
      currentUser = null;
      msg.textContent = 'Queued. Log in to sync.';
      updateStatus();
      return;
    }
    const data = await res.json();
    if (data.error) throw new Error(data.error);
    msg.textContent = 'Analysis complete.';
    out.innerHTML = renderAnalysis(data.analysis || '');
  } catch (e) {
    enqueue('paragraph', { text });
    msg.textContent = 'Connection failed. Queued.';
  }
}
window.addEventListener('online', () => { updateStatus(); syncQueue(); });
window.addEventListener('offline', updateStatus);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/mobile/sw.js').catch(() => {});
checkAuth();
</script>
</body>
</html>
"""


# ──────────────────────────────────────────────────────────────────────────────
# The full SPA template (CSS + JS with auth layer)
# ──────────────────────────────────────────────────────────────────────────────

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VocabLens</title>
<style>
  :root {
    --bg: #F6F4F1; --bg-warm: #EFECE8; --card: #FFFFFF; --card-raised: #FFFFFF;
    --border: #E6E2DC; --border-light: #F0EDE8;
    --text: #3A3632; --sub: #9B9590; --muted: #C4BFB8;
    --accent: #8B7E74; --accent-light: #A69B91; --accent-bg: rgba(139,126,116,.08);
    --green: #8FA89A; --green-bg: rgba(143,168,154,.12);
    --red: #C4807A; --red-bg: rgba(196,128,122,.1);
    --orange: #C4A46A; --orange-bg: rgba(196,164,106,.12);
    --shadow-sm: 0 1px 3px rgba(58,54,50,.04), 0 1px 2px rgba(58,54,50,.06);
    --shadow-md: 0 4px 12px rgba(58,54,50,.06), 0 2px 4px rgba(58,54,50,.04);
    --shadow-lg: 0 8px 28px rgba(58,54,50,.08), 0 4px 8px rgba(58,54,50,.04);
    --shadow-hover: 0 12px 36px rgba(58,54,50,.1), 0 4px 12px rgba(58,54,50,.06);
    --radius: 16px; --radius-sm: 10px; --radius-xs: 7px;
    --sans: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
    --serif: ui-serif, Georgia, "Times New Roman", serif;
    --mono: ui-monospace, "SF Mono", Menlo, monospace;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
         background: var(--bg); color: var(--text); line-height: 1.6;
         -webkit-font-smoothing: antialiased; }

  /* ── Nav ─────────────────────────────── */
  nav { display: flex; gap: 6px; padding: 16px 28px; align-items: center;
        background: var(--card); border-bottom: 1px solid var(--border-light);
        box-shadow: var(--shadow-sm); position: sticky; top: 0; z-index: 100; }
  nav .logo { font-size: 18px; font-weight: 700; margin-right: auto; cursor: pointer;
              color: var(--accent); text-decoration: none; letter-spacing: -.3px; }
  nav a { color: var(--sub); text-decoration: none; padding: 7px 14px; border-radius: var(--radius-xs);
          font-size: 13px; font-weight: 500; transition: all .2s; }
  nav a:hover { color: var(--text); background: var(--bg); }
  nav a.active { color: var(--accent); background: var(--accent-bg); font-weight: 600; }
  nav .user-badge { font-size: 12px; color: var(--sub); padding: 5px 12px;
      border-radius: 999px; background: var(--bg-warm); border: 1px solid var(--border-light);
      cursor: pointer; transition: all .2s; margin-left: 8px; }
  nav .user-badge:hover { color: var(--text); border-color: var(--border); }

  /* ── Auth pages ─────────────────────── */
  .auth-page { display: flex; flex-direction: column; align-items: center; padding: 80px 24px; }
  .auth-card { background: var(--card); border: 1px solid var(--border-light);
      border-radius: 20px; padding: 40px 36px; width: 100%; max-width: 400px;
      box-shadow: var(--shadow-lg); }
  .auth-card h2 { font-size: 24px; font-weight: 700; margin-bottom: 6px; text-align: center; }
  .auth-card .sub { font-size: 13px; color: var(--sub); text-align: center; margin-bottom: 28px; }
  .auth-field { margin-bottom: 16px; }
  .auth-field label { font-size: 12px; color: var(--sub); font-weight: 600; display: block;
      margin-bottom: 5px; text-transform: uppercase; letter-spacing: .5px; }
  .auth-field input { width: 100%; padding: 12px 16px; border-radius: var(--radius-sm);
      border: 1.5px solid var(--border); background: var(--bg); color: var(--text);
      font-size: 15px; outline: none; transition: all .2s; }
  .auth-field input:focus { border-color: var(--accent-light);
      box-shadow: 0 0 0 3px rgba(139,126,116,.08); }
  .auth-btn { width: 100%; padding: 13px; border-radius: var(--radius-sm); border: none;
      background: var(--accent); color: #fff; font-size: 15px; font-weight: 600;
      cursor: pointer; transition: all .2s; margin-top: 8px; }
  .auth-btn:hover { background: var(--accent-light); box-shadow: var(--shadow-md); }
  .auth-error { color: var(--red); font-size: 13px; text-align: center; margin-top: 12px; min-height: 20px; }
  .auth-switch { font-size: 13px; color: var(--sub); text-align: center; margin-top: 20px; }
  .auth-switch a { color: var(--accent); cursor: pointer; font-weight: 600; }
  .auth-switch a:hover { text-decoration: underline; }

  /* ── Home page ──────────────────────── */
  .home { display: flex; flex-direction: column; align-items: center; padding: 72px 24px 40px; }
  .home-title { font-size: 32px; font-weight: 700; margin-bottom: 6px; letter-spacing: -.5px; color: var(--text); }
  .home-sub { font-size: 14px; color: var(--muted); margin-bottom: 44px; font-weight: 400; }

  .dict-search-home { width: 100%; max-width: 580px; position: relative; margin-bottom: 44px; }
  .dict-search-home input { width: 100%; padding: 16px 22px; padding-right: 88px;
      border-radius: 14px; border: 1.5px solid var(--border); background: var(--card);
      color: var(--text); font-size: 18px; outline: none; transition: all .25s;
      box-shadow: var(--shadow-sm); }
  .dict-search-home input:focus { border-color: var(--accent-light);
      box-shadow: var(--shadow-md), 0 0 0 3px rgba(139,126,116,.08); }
  .dict-search-home input::placeholder { color: var(--muted); }
  .dict-search-home .search-btn { position: absolute; right: 7px; top: 50%; transform: translateY(-50%);
      background: var(--accent); color: #fff; border: none; border-radius: var(--radius-sm);
      padding: 9px 18px; font-size: 14px; font-weight: 600; cursor: pointer; transition: all .2s; }
  .dict-search-home .search-btn:hover { background: var(--accent-light); box-shadow: var(--shadow-sm); }

  .dict-results-home { width: 100%; max-width: 580px; margin-bottom: 28px; }
  .dict-result { background: var(--card); border: 1px solid var(--border-light);
      border-radius: var(--radius); padding: 26px; margin-bottom: 14px;
      box-shadow: var(--shadow-md); animation: fadeIn .25s ease; }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
  .dict-word { font-size: 26px; font-weight: 700; color: var(--accent); margin-bottom: 4px;
      display: flex; align-items: center; gap: 10px; }
  .dict-phonetic { font-size: 15px; color: var(--sub); font-style: italic; font-weight: 400; }
  .dict-section { margin-top: 14px; }
  .dict-section-title { font-size: 11px; color: var(--muted); text-transform: uppercase;
      letter-spacing: .8px; margin-bottom: 5px; font-weight: 600; }
  .dict-section-body { font-size: 14px; line-height: 1.75; white-space: pre-wrap; }
  .dict-section-body.zh { color: var(--text); }
  .dict-section-body.en { color: var(--sub); }
  .dict-add-btn { margin-top: 18px; background: var(--green); color: #fff; border: none;
      border-radius: var(--radius-sm); padding: 9px 20px; font-size: 13px; font-weight: 600;
      cursor: pointer; transition: all .2s; }
  .dict-add-btn:hover { box-shadow: var(--shadow-sm); filter: brightness(1.05); }
  .dict-add-btn:disabled { opacity: .4; cursor: not-allowed; }
  .dict-add-btn.added { background: var(--bg-warm); color: var(--sub); }
  .dict-extras { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--border-light); }
  .dict-extras-title { font-size: 11px; color: var(--muted); text-transform: uppercase;
      letter-spacing: .8px; margin-bottom: 6px; font-weight: 600; }
  .dict-synonyms { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
  .dict-syn-chip { padding: 4px 12px; border-radius: 999px; font-size: 12px;
      background: var(--accent-bg); color: var(--accent); border: 1px solid rgba(139,126,116,.15);
      cursor: pointer; transition: all .2s; font-weight: 500; }
  .dict-syn-chip:hover { background: rgba(139,126,116,.15); box-shadow: var(--shadow-sm); }
  .dict-example { font-size: 13px; color: var(--sub); line-height: 1.65; margin-bottom: 6px;
      padding-left: 12px; border-left: 2px solid var(--border); font-style: italic; }

  .dict-history { width: 100%; max-width: 580px; margin-bottom: 40px; }
  .dict-history-title { font-size: 11px; color: var(--muted); text-transform: uppercase;
      letter-spacing: .8px; margin-bottom: 10px; font-weight: 600; }
  .dict-history-chips { display: flex; flex-wrap: wrap; gap: 7px; }
  .dict-history-chip { padding: 5px 14px; border-radius: 999px; background: var(--card);
      border: 1px solid var(--border); color: var(--text); font-size: 13px;
      cursor: pointer; transition: all .2s; box-shadow: var(--shadow-sm); }
  .dict-history-chip:hover { border-color: var(--accent-light); color: var(--accent);
      box-shadow: var(--shadow-md); }

  .home-cards { display: flex; gap: 20px; width: 100%; max-width: 580px; }
  .home-card { flex: 1; background: var(--card); border: 1px solid var(--border-light);
      border-radius: 20px; padding: 30px 24px; text-align: center; cursor: pointer;
      transition: all .25s; text-decoration: none; color: var(--text); display: flex;
      flex-direction: column; align-items: center; gap: 12px; box-shadow: var(--shadow-md); }
  .home-card:hover { transform: translateY(-4px); box-shadow: var(--shadow-hover); border-color: var(--border); }
  .home-card-icon { width: 68px; height: 68px; border-radius: 18px;
      display: flex; align-items: center; justify-content: center; font-size: 32px; background: var(--bg-warm); }
  .home-card-title { font-size: 16px; font-weight: 700; color: var(--text); }
  .home-card-sub { font-size: 12px; color: var(--sub); }
  .home-card.review-card-home .home-card-icon { background: var(--green-bg); }

  /* ── Notebook ────────────────────────── */
  .container { max-width: 1000px; margin: 0 auto; padding: 28px; }
  .toolbar { display: flex; gap: 10px; margin-bottom: 20px; flex-wrap: wrap; }
  .toolbar input { flex: 1; min-width: 200px; padding: 10px 16px; border-radius: var(--radius-sm);
      border: 1.5px solid var(--border); background: var(--card); color: var(--text);
      font-size: 14px; outline: none; box-shadow: var(--shadow-sm); transition: all .2s; }
  .toolbar input:focus { border-color: var(--accent-light); }
  .stats { display: flex; gap: 14px; margin-bottom: 22px; }
  .stat { background: var(--card); padding: 16px 20px; border-radius: var(--radius);
      flex: 1; text-align: center; box-shadow: var(--shadow-sm); border: 1px solid var(--border-light); }
  .stat .num { font-size: 26px; font-weight: 700; color: var(--accent); }
  .stat .label { font-size: 11px; color: var(--muted); margin-top: 3px; text-transform: uppercase;
      letter-spacing: .5px; font-weight: 500; }

  .import-toggle { background: var(--card); border: 1px solid var(--border); color: var(--accent);
      border-radius: var(--radius-sm); padding: 8px 18px; font-size: 13px; font-weight: 600;
      cursor: pointer; transition: all .2s; margin-bottom: 20px; box-shadow: var(--shadow-sm); }
  .import-toggle:hover { box-shadow: var(--shadow-md); border-color: var(--accent-light); }
  .import-section { background: var(--card); border: 1px solid var(--border-light);
      border-radius: var(--radius); padding: 22px; margin-bottom: 24px; display: none; box-shadow: var(--shadow-md); }
  .import-section.open { display: block; }
  .import-methods { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
  .import-box h3 { font-size: 13px; font-weight: 600; margin-bottom: 10px; color: var(--accent); }
  .import-box textarea { width: 100%; min-height: 120px; padding: 10px; border-radius: var(--radius-sm);
      border: 1.5px solid var(--border); background: var(--bg); color: var(--text);
      font-size: 13px; font-family: inherit; outline: none; resize: vertical; }
  .import-box textarea::placeholder { color: var(--muted); }
  .import-hint { font-size: 11px; color: var(--muted); margin-top: 6px; }
  .file-upload-area { border: 2px dashed var(--border); border-radius: var(--radius); padding: 24px 16px;
      text-align: center; cursor: pointer; transition: all .2s; position: relative; background: var(--bg); }
  .file-upload-area:hover { border-color: var(--accent-light); background: var(--accent-bg); }
  .file-upload-area input[type=file] { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
  .file-upload-icon { font-size: 26px; margin-bottom: 6px; }
  .file-upload-label { font-size: 12px; color: var(--sub); }
  .file-upload-label b { color: var(--accent); }
  .file-name { font-size: 12px; color: var(--green); margin-top: 6px; }
  .import-actions { display: flex; gap: 10px; align-items: center; }
  .btn-parse { background: var(--accent); color: #fff; border: none; border-radius: var(--radius-sm);
      padding: 8px 20px; font-size: 13px; font-weight: 600; cursor: pointer; }
  .btn-import { background: var(--green); color: #fff; border: none; border-radius: var(--radius-sm);
      padding: 8px 20px; font-size: 13px; font-weight: 600; cursor: pointer; }
  .import-preview { margin-top: 14px; }
  .import-preview table { width: 100%; }
  .import-preview thead th { text-align: left; }
  .import-preview .cb { width: 30px; text-align: center; }
  .import-preview .status-new { color: var(--green); font-size: 12px; font-weight: 500; }
  .import-preview .status-exists { color: var(--muted); font-size: 12px; }
  .import-result { padding: 12px 16px; border-radius: var(--radius-sm); background: var(--green-bg);
      border: 1px solid rgba(143,168,154,.25); color: var(--green); font-size: 13px; margin-top: 12px; }
  .select-actions { display: flex; gap: 8px; margin-bottom: 8px; }
  .select-actions button { background: var(--card); border: 1px solid var(--border); color: var(--sub);
      border-radius: var(--radius-xs); padding: 4px 12px; font-size: 11px; cursor: pointer; }

  table { width: 100%; border-collapse: separate; border-spacing: 0; }
  thead th { text-align: left; padding: 10px 14px; font-size: 11px; color: var(--muted);
             text-transform: uppercase; letter-spacing: .6px; font-weight: 600;
             border-bottom: 1px solid var(--border); }
  tbody tr { transition: all .15s; }
  tbody tr:hover { background: var(--accent-bg); }
  tbody td { padding: 14px; border-bottom: 1px solid var(--border-light); font-size: 14px; vertical-align: top; }
  .word-cell { font-weight: 600; color: var(--accent); display: flex; align-items: center; gap: 8px; }
  .phonetic { font-size: 12px; color: var(--muted); font-weight: 400; font-style: italic; }
  .speak-btn { background: none; border: none; color: var(--muted); cursor: pointer;
               font-size: 14px; padding: 2px 6px; border-radius: var(--radius-xs); transition: all .15s; }
  .speak-btn:hover { color: var(--accent); background: var(--accent-bg); }
  .def-zh { color: var(--text); margin-bottom: 4px; white-space: pre-wrap; }
  .def-en { color: var(--sub); font-size: 12px; white-space: pre-wrap; }
  .empty { text-align: center; padding: 60px 20px; color: var(--sub); }
  .sentences-cell { font-size: 13px; color: var(--sub); max-width: 280px; }
  .del-btn { background: none; border: none; color: var(--muted); cursor: pointer;
             font-size: 16px; padding: 4px 8px; border-radius: var(--radius-xs); transition: all .15s; }
  .del-btn:hover { color: var(--red); background: var(--red-bg); }

  .section-title { font-size: 17px; font-weight: 700; margin: 36px 0 14px 0;
                   display: flex; align-items: center; gap: 8px; color: var(--text); }
  .section-title small { color: var(--muted); font-size: 12px; font-weight: 400; }
  .sent-card { background: var(--card); border: 1px solid var(--border-light);
               border-radius: var(--radius); padding: 18px 20px; margin-bottom: 12px;
               position: relative; box-shadow: var(--shadow-sm); }
  .sent-card:hover { box-shadow: var(--shadow-md); }
  .sent-text { font-size: 14px; color: var(--text); line-height: 1.6; }
  .sent-structure { font-size: 12px; color: var(--accent); font-family: ui-monospace, monospace;
                    margin-top: 8px; background: var(--accent-bg); padding: 8px 12px;
                    border-radius: var(--radius-xs); border-left: 3px solid var(--accent-light);
                    white-space: pre-wrap; }
  .sent-translation { font-size: 13px; color: var(--sub); margin-top: 8px; }
  .sent-meta { font-size: 11px; color: var(--muted); margin-top: 10px; }
  .sent-card .del-btn { position: absolute; top: 12px; right: 12px; }

  /* ── Zen Review ─────────────────────── */
  .zen { display: flex; flex-direction: column; align-items: center; padding: 40px 24px; min-height: calc(100vh - 60px); }
  .zen-progress { width: 100%; max-width: 480px; margin-bottom: 32px; }
  .zen-progress-bar { height: 4px; background: var(--bg-warm); border-radius: 2px;
      overflow: hidden; border: 1px solid var(--border-light); }
  .zen-progress-fill { height: 100%; border-radius: 2px; transition: width .6s cubic-bezier(.4,0,.2,1);
      background: linear-gradient(90deg, var(--accent-light), var(--green)); }
  .zen-progress-label { font-size: 11px; color: var(--muted); text-align: center; margin-top: 6px; }
  .zen-card { width: 100%; max-width: 480px; background: var(--card);
      border: 1px solid var(--border-light); border-radius: 24px;
      box-shadow: var(--shadow-lg); padding: 40px 36px; text-align: center;
      animation: zenCardIn .4s cubic-bezier(.4,0,.2,1); position: relative; overflow: hidden; }
  @keyframes zenCardIn { from { opacity: 0; transform: translateY(16px) scale(.97); } to { opacity: 1; transform: none; } }
  .zen-word { font-size: 36px; font-weight: 700; color: var(--accent); letter-spacing: -.5px; margin-bottom: 4px; }
  .zen-phonetic { font-size: 15px; color: var(--muted); font-style: italic; margin-bottom: 6px; }
  .zen-speak { background: none; border: none; font-size: 22px; cursor: pointer;
      color: var(--muted); padding: 4px 8px; border-radius: 8px; margin-bottom: 20px; display: inline-block; }
  .zen-speak:hover { color: var(--accent); background: var(--accent-bg); }
  .zen-def-area { position: relative; min-height: 80px; margin-bottom: 24px; }
  .zen-def { font-size: 16px; line-height: 1.7; color: var(--text); white-space: pre-wrap; transition: opacity 5s linear; }
  .zen-def.fading { opacity: 0; }
  .zen-def.peeking { opacity: 1 !important; transition: opacity .1s; }
  .zen-def-hint { position: absolute; inset: 0; display: flex; align-items: center;
      justify-content: center; pointer-events: none; opacity: 0; transition: opacity .5s;
      font-size: 13px; color: var(--muted); }
  .zen-def.fading ~ .zen-def-hint { opacity: .6; }
  .zen-def.peeking ~ .zen-def-hint { opacity: 0; }
  .zen-actions { display: flex; gap: 10px; justify-content: center; margin-bottom: 28px; }
  .zen-act-btn { width: 48px; height: 48px; border-radius: 50%; border: 1.5px solid var(--border);
      background: var(--bg); color: var(--sub); font-size: 20px; cursor: pointer;
      display: flex; align-items: center; justify-content: center; transition: all .25s; position: relative; }
  .zen-act-btn:hover { border-color: var(--accent-light); color: var(--accent); background: var(--accent-bg); }
  .zen-act-btn.active { border-color: var(--accent); color: var(--accent); background: var(--accent-bg); }
  .zen-act-btn .label { position: absolute; bottom: -20px; font-size: 10px; color: var(--muted); white-space: nowrap; }
  .zen-nav { display: flex; gap: 14px; width: 100%; max-width: 480px; }
  .zen-btn { flex: 1; padding: 14px; border-radius: 14px; border: none; font-size: 15px; font-weight: 600; cursor: pointer; transition: all .25s; }
  .zen-btn-again { background: var(--bg-warm); color: var(--sub); border: 1px solid var(--border); }
  .zen-btn-again:hover { background: var(--orange-bg); color: var(--orange); }
  .zen-btn-know { background: var(--green); color: #fff; }
  .zen-btn-know:hover { box-shadow: var(--shadow-md); filter: brightness(1.05); }
  .zen-mic-feedback { margin-top: 12px; font-size: 13px; color: var(--sub); min-height: 20px; }
  .zen-mic-feedback.match { color: var(--green); }
  .zen-mic-feedback.partial { color: var(--orange); }
  .zen-mic-feedback.listening { color: var(--accent-light); }
  .zen-canvas-wrap { position: absolute; inset: 0; z-index: 10; border-radius: 24px;
      background: rgba(246,244,241,.85); backdrop-filter: blur(8px);
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      opacity: 0; pointer-events: none; transition: opacity .3s; }
  .zen-canvas-wrap.active { opacity: 1; pointer-events: auto; }
  .zen-canvas-wrap canvas { border-radius: 16px; cursor: crosshair; }
  .zen-canvas-hint { font-size: 12px; color: var(--muted); margin-top: 10px; }
  .zen-canvas-word { position: absolute; font-size: 28px; font-weight: 300;
      color: var(--accent-light); opacity: 0; transition: opacity .8s; pointer-events: none; }
  .zen-canvas-word.show { opacity: .35; }
  .zen-canvas-close { position: absolute; top: 14px; right: 14px; background: none;
      border: none; font-size: 18px; color: var(--muted); cursor: pointer; z-index: 11; }
  .zen-done { text-align: center; padding: 80px 20px; animation: zenCardIn .5s; }
  .zen-done .icon { font-size: 56px; margin-bottom: 16px; }
  .zen-done .title { font-size: 22px; font-weight: 700; color: var(--text); margin-bottom: 6px; }
  .zen-done .sub { font-size: 14px; color: var(--sub); }




  /* Paragraph analysis */
  .para-section { width: 100%; max-width: 580px; margin-top: 36px; }
  .para-title { font-size: 16px; font-weight: 700; margin-bottom: 4px; }
  .para-sub { font-size: 12px; color: var(--sub); margin-bottom: 12px; }
  .para-textarea { width: 100%; min-height: 120px; padding: 14px; border-radius: var(--radius-sm);
      border: 1.5px solid var(--border); background: var(--card); color: var(--text);
      font-size: 14px; font-family: var(--serif); line-height: 1.7; outline: none;
      resize: vertical; box-shadow: var(--shadow-sm); transition: border-color .2s; }
  .para-textarea:focus { border-color: var(--accent-light);
      box-shadow: var(--shadow-sm), 0 0 0 3px rgba(139,126,116,.06); }
  .para-textarea::placeholder { color: var(--muted); }
  .para-btn { margin-top: 10px; background: var(--accent); color: #fff; border: none;
      border-radius: var(--radius-sm); padding: 10px 22px; font-size: 14px;
      font-weight: 600; cursor: pointer; transition: all .2s; }
  .para-btn:hover { background: var(--accent-light); box-shadow: var(--shadow-sm); }
  .para-result { margin-top: 16px; font-size: 14px; line-height: 1.75; color: var(--text); }
  .para-result h3.para-h { font-size: 16px; font-weight: 700; color: var(--accent);
      margin: 20px 0 8px; padding-bottom: 4px; border-bottom: 1px solid var(--border-light); }
  .para-result h4.para-h4 { font-size: 14px; font-weight: 600; color: var(--text); margin: 14px 0 6px; }
  .para-result code { font-family: var(--mono); font-size: 13px; background: var(--bg-warm);
      padding: 1px 5px; border-radius: 4px; color: var(--accent); }
  .para-result li { margin-bottom: 6px; margin-left: 16px; }
  .para-result b { color: var(--text); }
  .para-saved-msg { background: var(--green-bg); color: var(--green); border: 1px solid rgba(143,168,154,.3);
      border-radius: var(--radius-sm); padding: 10px 14px; font-size: 13px; font-weight: 600; margin-bottom: 16px; }
  .para-add-sent { font-family: var(--sans); font-size: 11px; font-weight: 600; color: var(--accent);
      background: #fff; border: 1px solid var(--border); border-radius: 999px; padding: 3px 10px;
      cursor: pointer; margin-left: 6px; transition: all .15s; vertical-align: middle; }
  .para-add-sent:hover { background: var(--bg-warm); border-color: var(--accent-light); }
  .para-add-sent.added { color: var(--green); border-color: rgba(143,168,154,.5); cursor: default; }
  .para-add-sent:disabled { opacity: .5; cursor: wait; }
  .para-sentences { margin-top: 20px; }
  .para-sent-card { background: var(--card); border: 1px solid var(--border-light);
      border-radius: var(--radius-sm); padding: 14px 16px; margin-bottom: 10px;
      box-shadow: var(--shadow-sm); }
  .para-sent-en { font-family: var(--serif); font-size: 15px; color: var(--text);
      line-height: 1.65; margin-bottom: 6px; }
  .para-sent-zh { font-size: 13px; color: var(--sub); line-height: 1.6; margin-bottom: 6px; }
  .para-sent-analysis { font-size: 12px; color: var(--accent); line-height: 1.55;
      background: var(--bg-warm); padding: 8px 10px; border-radius: var(--radius-xs);
      margin-bottom: 8px; }

  /* ── Shadow Listening ──────────────── */
  .shadow-setup { max-width: 720px; margin: 0 auto; padding: 28px; }
  .shadow-setup h2 { font-size: 20px; font-weight: 700; margin-bottom: 6px; }
  .shadow-setup .sub { font-size: 13px; color: var(--sub); margin-bottom: 24px; }
  .shadow-url-area { margin-bottom: 20px; }
  .shadow-url-area input { width: 100%; padding: 14px 18px; border-radius: var(--radius-sm);
      border: 1.5px solid var(--border); background: var(--card); color: var(--text);
      font-size: 14px; outline: none; box-shadow: var(--shadow-sm); transition: all .2s; }
  .shadow-url-area input:focus { border-color: var(--accent-light);
      box-shadow: var(--shadow-sm), 0 0 0 3px rgba(139,126,116,.06); }
  .shadow-mode-tabs { display: flex; gap: 8px; margin: 0 0 18px; flex-wrap: wrap; }
  .shadow-mode-tab { border: 1px solid var(--border); background: var(--card); color: var(--sub);
      border-radius: 999px; padding: 7px 14px; font-size: 12.5px; font-weight: 600;
      cursor: pointer; transition: all .18s; }
  .shadow-mode-tab:hover { color: var(--text); border-color: var(--accent-light); }
  .shadow-mode-tab.active { background: var(--accent); color: #fff; border-color: var(--accent); }
  .shadow-file-box { border: 1.5px dashed var(--border); border-radius: var(--radius);
      background: var(--card); padding: 16px; margin-bottom: 14px; box-shadow: var(--shadow-sm); }
  .shadow-file-box input { width: 100%; font-size: 13px; color: var(--sub); }
  .shadow-file-hint { font-size: 12px; color: var(--sub); margin-top: 8px; line-height: 1.5; }
  .shadow-manual-toggle { font-size: 12px; color: var(--sub); cursor: pointer;
      margin-top: 8px; display: inline-block; }
  .shadow-manual-toggle:hover { color: var(--accent); }
  .shadow-input-area { position: relative; margin-bottom: 20px; }
  .shadow-input-area textarea { width: 100%; min-height: 120px; padding: 16px;
      border-radius: var(--radius); border: 1.5px solid var(--border);
      background: var(--card); color: var(--text); font-size: 16px;
      font-family: inherit; outline: none; resize: vertical; line-height: 1.7;
      box-shadow: var(--shadow-sm); transition: border-color .2s; }
  .shadow-input-area textarea:focus { border-color: var(--accent-light);
      box-shadow: var(--shadow-md), 0 0 0 3px rgba(139,126,116,.06); }
  .shadow-input-area textarea::placeholder { color: var(--muted); }
  .shadow-actions { display: flex; gap: 10px; margin-bottom: 28px; }
  .shadow-btn { padding: 10px 22px; border-radius: var(--radius-sm); border: none;
      font-size: 14px; font-weight: 600; cursor: pointer; transition: all .2s; }
  .shadow-btn-primary { background: var(--accent); color: #fff; }
  .shadow-btn-primary:hover { background: var(--accent-light); box-shadow: var(--shadow-sm); }
  .shadow-btn-secondary { background: var(--card); color: var(--sub);
      border: 1px solid var(--border); }
  .shadow-btn-secondary:hover { color: var(--text); border-color: var(--accent-light); }

  /* Shadow page (split view) — breaks out of .container constraints */
  .container:has(.sh-page) { max-width: none; padding: 0; display: flex; align-items: center; justify-content: center; min-height: calc(100vh - 60px); }
  .sh-page {
    width: min(1400px, 97vw); height: min(95vh, 900px);
    background: var(--card); border: 1px solid var(--border-light);
    border-radius: var(--radius); box-shadow: var(--shadow-lg);
    display: flex; flex-direction: row; overflow: hidden;
    position: relative; margin: 0 auto;
  }
  /* left video pane */
  .sh-videopane {
    width: 50%; flex-shrink: 0; border-right: 1px solid var(--border);
    background: linear-gradient(180deg, #FCFBFA, var(--bg-warm));
    padding: 30px 32px; display: flex; flex-direction: column; gap: 22px;
  }
  .sh-bigvideo {
    width: 100%; aspect-ratio: 16 / 9; border-radius: var(--radius-sm);
    position: relative; overflow: hidden; cursor: pointer; box-shadow: var(--shadow-md);
    border: 1px solid rgba(0,0,0,.06);
    background: radial-gradient(85% 95% at 76% 14%, #F2D9B3 0%, #DEBB90 24%, #BBA189 56%, #8E8175 100%);
  }
  .sh-bigvideo::after {
    content: ""; position: absolute; inset: 0;
    background: radial-gradient(45% 60% at 22% 80%, rgba(255,255,255,.26), transparent 70%);
    pointer-events: none;
  }
  .sh-bigvideo iframe { position: absolute; top: 0; left: 0; width: 100%; height: 120%; z-index: 1; }
  .sh-local-video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain;
      background: #000; z-index: 1; }
  .sh-local-audio { position: absolute; left: 32px; right: 32px; bottom: 30px; width: calc(100% - 64px);
      z-index: 2; }
  .sh-audio-visual {
    position: absolute; inset: 0; z-index: 1; display: grid; place-items: center;
    background: radial-gradient(85% 95% at 76% 14%, #F2D9B3 0%, #BBA189 56%, #60584F 100%);
    color: rgba(255,255,255,.92); text-align: center; padding: 34px;
  }
  .sh-audio-visual .name { font-family: var(--serif); font-size: 22px; font-weight: 600; line-height: 1.25; max-width: 85%; }
  .sh-audio-visual .kind { margin-top: 8px; font-size: 11px; letter-spacing: .12em; text-transform: uppercase; opacity: .72; }
  .sh-bv-tag {
    position: absolute; top: 14px; left: 14px; z-index: 2;
    font-size: 9.5px; font-weight: 700; letter-spacing: .1em; color: #fff;
    background: rgba(58,54,50,.4); padding: 3px 9px; border-radius: 6px; backdrop-filter: blur(3px);
  }
  .sh-bv-title {
    position: absolute; left: 18px; bottom: 16px; right: 18px; z-index: 2; color: #fff;
    font-family: var(--serif); font-size: 23px; font-weight: 600; line-height: 1.2;
    text-shadow: 0 1px 8px rgba(40,30,20,.4); pointer-events: none;
  }
  .sh-bv-channel { font-size: 12px; font-weight: 500; opacity: .9; margin-top: 3px; }
  .sh-bv-play {
    position: absolute; inset: 0; margin: auto; width: 72px; height: 72px; z-index: 2;
    border-radius: 50%; background: rgba(255,255,255,.9); display: grid; place-items: center;
    box-shadow: 0 4px 18px rgba(40,30,20,.3); transition: transform .18s, background .2s;
    border: none; cursor: pointer;
  }
  .sh-bigvideo:hover .sh-bv-play { transform: scale(1.06); background: #fff; }
  .sh-bv-play svg { width: 28px; height: 28px; margin-left: 4px; color: var(--accent); }
  .sh-bv-play.idle { animation: shBreathe 2.4s ease-in-out infinite; }
  .sh-imm-toggle {
    position: absolute; top: 14px; right: 14px; z-index: 3;
    display: flex; align-items: center; gap: 6px; cursor: pointer;
    font-family: var(--sans); font-size: 11.5px; font-weight: 600; color: #fff;
    background: rgba(40,32,26,.4); border: 1px solid rgba(255,255,255,.25);
    backdrop-filter: blur(4px); border-radius: 999px; padding: 6px 12px;
    transition: background .18s;
  }
  .sh-imm-toggle:hover { background: rgba(40,32,26,.62); }
  .sh-imm-toggle svg { width: 14px; height: 14px; }

  /* Immersive mode — same page, just fullscreen with video expanded */
  .sh-page-immersive { width: 100vw !important; height: 100vh !important;
      max-width: none !important; border-radius: 0 !important;
      border: none !important; box-shadow: none !important; }
  .sh-page-immersive .sh-videopane { width: 100% !important; border: none !important;
      padding: 0 !important; gap: 0 !important; background: #000 !important; }
  .sh-page-immersive .sh-surface { display: none !important; }
  .sh-page-immersive .sh-vmeta,
  .sh-page-immersive .sh-scrub,
  .sh-page-immersive .sh-legend,
  .sh-page-immersive .sh-pane-foot { display: none !important; }
  .sh-page-immersive .sh-bigvideo { flex: 1 !important; aspect-ratio: auto !important;
      border-radius: 0 !important; box-shadow: none !important; border: none !important; }
  .sh-page-immersive .sh-bigvideo iframe { width: 100% !important; height: 120% !important; }
  .sh-page-immersive .sh-bv-play,
  .sh-page-immersive .sh-bv-title,
  .sh-page-immersive .sh-bv-tag { display: none !important; }
  /* Show the typing bar at bottom in immersive */
  .sh-page-immersive .sh-videopane::after {
      content: ''; display: block; flex-shrink: 0; height: 0; }
  .sh-page-immersive .sh-imm-toggle { display: none !important; }

  .sh-imm-jot { display: none !important; }
  .sh-page-immersive .sh-imm-jot { display: flex !important;
      flex-shrink: 0; align-items: center; gap: 12px;
      background: #1a1a1a; border-top: 1px solid rgba(255,255,255,.1);
      padding: 14px 24px; }
  .sh-page-immersive .sh-imm-jot input { flex: 1; background: transparent; border: none;
      outline: none; color: #fff; font-family: var(--serif); font-style: italic;
      font-size: 17px; caret-color: #fff; }
  .sh-page-immersive .sh-imm-jot input::placeholder { color: rgba(255,255,255,.35); }
  .sh-imm-ek { display: flex; align-items: center; gap: 7px; font-size: 11.5px;
      color: rgba(255,255,255,.5); white-space: nowrap; }
  .sh-imm-ek kbd { font-family: var(--sans); font-size: 11px; background: rgba(255,255,255,.12);
      border: 1px solid rgba(255,255,255,.25); border-radius: 5px; padding: 1px 6px; color: #fff; }
  .sh-imm-exit-btn { position: absolute; top: 16px; right: 16px; z-index: 3;
      display: none; align-items: center; gap: 7px; cursor: pointer;
      font-family: var(--sans); font-size: 12.5px; font-weight: 600; color: #fff;
      background: rgba(0,0,0,.6); border: 1px solid rgba(255,255,255,.25);
      backdrop-filter: blur(6px); border-radius: 999px; padding: 8px 15px; }
  .sh-page-immersive .sh-imm-exit-btn { display: flex; }
  .sh-imm-exit-btn:hover { background: rgba(0,0,0,.8); }

  .sh-imm-jot { flex-shrink: 0; display: flex; align-items: center; gap: 12px;
      background: #1a1a1a; border-top: 1px solid rgba(255,255,255,.1);
      padding: 14px 24px; }
  .sh-imm-jot input { flex: 1; background: transparent; border: none; outline: none; color: #fff;
      font-family: var(--serif); font-style: italic; font-size: 17px; caret-color: #fff; }
  .sh-imm-jot input::placeholder { color: rgba(255,255,255,.35); }
  .sh-imm-ek { display: flex; align-items: center; gap: 7px; font-size: 11.5px;
      color: rgba(255,255,255,.5); white-space: nowrap; }
  .sh-imm-ek kbd { font-family: var(--sans); font-size: 11px; background: rgba(255,255,255,.12);
      border: 1px solid rgba(255,255,255,.25); border-radius: 5px; padding: 1px 6px; color: #fff; }
  @keyframes shBreathe { 0%,100% { box-shadow: 0 4px 18px rgba(40,30,20,.3), 0 0 0 0 rgba(255,255,255,.6); } 50% { box-shadow: 0 4px 18px rgba(40,30,20,.3), 0 0 0 16px rgba(255,255,255,0); } }

  .sh-vmeta { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
  .sh-vtitle { font-size: 16px; font-weight: 600; color: var(--text); }
  .sh-vchannel { font-size: 12.5px; color: var(--sub); margin-top: 2px; }
  .sh-vcounts { font-size: 12.5px; color: var(--sub); font-variant-numeric: tabular-nums; white-space: nowrap; text-align: right; }
  .sh-vcounts b { color: var(--green); font-weight: 600; }
  .sh-vcounts .hd { color: var(--accent); font-weight: 600; }

  .sh-play-btn {
    flex-shrink: 0; width: 42px; height: 42px; border-radius: 50%;
    border: none; cursor: pointer; background: var(--accent); color: #fff;
    display: grid; place-items: center; transition: transform .15s, background .2s; box-shadow: var(--shadow-sm);
  }
  .sh-play-btn:hover { background: #7c7066; transform: scale(1.04); }
  .sh-play-btn svg { width: 16px; height: 16px; }
  .sh-scrub { display: flex; align-items: center; gap: 11px; }
  .sh-scrub-time { font-family: var(--mono); font-size: 11px; color: var(--sub); font-variant-numeric: tabular-nums; min-width: 34px; }
  .sh-track { position: relative; flex: 1; height: 6px; border-radius: 999px; background: var(--border); cursor: pointer; }
  .sh-track-fill { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 999px; background: var(--accent); }
  .sh-track-rev { position: absolute; top: 0; bottom: 0; border-radius: 999px; background: rgba(143,168,154,.55); }
  .sh-track-handle { position: absolute; top: 50%; width: 13px; height: 13px; border-radius: 50%; background: #fff; border: 2px solid var(--accent); transform: translate(-50%, -50%); box-shadow: var(--shadow-sm); }

  .sh-legend { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
  .sh-lg { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--sub); }
  .sh-lg .sw { width: 11px; height: 11px; border-radius: 3px; }
  .sh-lg .sw.caught { background: linear-gradient(180deg, transparent 45%, rgba(143,168,154,.55) 45%); border: 1px solid rgba(143,168,154,.6); }
  .sh-lg .sw.missed { background: rgba(196,164,106,.22); border: 1px solid var(--orange); }
  .sh-lg .sw.hard { background: rgba(139,126,116,.12); border-bottom: 2px dotted var(--accent); border-radius: 0; }
  .sh-lg .sw.stop { background: var(--border); }
  .sh-pane-foot { margin-top: auto; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-top: 8px; border-top: 1px solid var(--border); }
  .sh-pane-hint { font-size: 11.5px; color: var(--sub); line-height: 1.4; }
  .sh-ghost-btn {
    font-size: 12px; color: var(--sub); cursor: pointer;
    background: transparent; border: 1px solid var(--border); border-radius: 999px;
    padding: 5px 13px; transition: all .15s;
  }
  .sh-ghost-btn:hover { color: var(--text); border-color: var(--accent-light); background: #fff; }

  /* writing surface */
  .sh-surface { width: 50%; flex: 1; overflow-y: auto; padding: 34px 52px 120px; scroll-behavior: smooth; }
  .sh-surface::-webkit-scrollbar { width: 10px; }
  .sh-surface::-webkit-scrollbar-thumb { background: var(--border); border-radius: 999px; border: 3px solid var(--card); }
  .sh-doc-head { margin-bottom: 26px; padding-bottom: 16px; border-bottom: 1px solid var(--border-light); }
  .sh-doc-kicker { font-size: 11px; letter-spacing: .12em; text-transform: uppercase; color: var(--accent-light); font-weight: 600; }
  .sh-doc-title { font-family: var(--serif); font-size: 27px; font-weight: 600; margin: 5px 0 3px; letter-spacing: -.01em; }
  .sh-doc-meta { font-size: 12.5px; color: var(--sub); }

  .sh-seg { position: relative; padding-left: 52px; margin-bottom: 16px; }
  .sh-seg-ts { position: absolute; left: 0; top: 7px; font-family: var(--mono); font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; user-select: none; }
  .sh-seg-text { font-family: var(--serif); font-size: 16px; line-height: 1.75; color: var(--text); }

  .sh-w { transition: background .15s; border-radius: 3px; padding: 0 .5px; }
  .sh-w.clickable { cursor: pointer; }
  .sh-w.clickable:hover { background: rgba(139,126,116,.1); }
  .sh-w-stop { color: var(--muted); }
  .sh-w-missed { color: #B58F4E; }
  .sh-w-caught { color: #51705F; font-weight: 600; background: linear-gradient(180deg, transparent 56%, rgba(143,168,154,.40) 56%, rgba(143,168,154,.40) 92%, transparent 92%); }
  .sh-w-hard { color: #6E6359; font-weight: 600; border-bottom: 1.6px dotted var(--accent-light); }
  .sh-w-caught.sh-w-hard { border-bottom: 1.6px dotted rgba(143,168,154,.85); }
  .sh-w.added::after { content: "\2022"; color: var(--green); font-size: .7em; vertical-align: super; margin-left: 1px; }

  .sh-w.animate { animation: shWordIn .44s cubic-bezier(.2,.7,.3,1) both; }
  @keyframes shWordIn { from { opacity: 0; transform: translateY(5px); filter: blur(2px); } to { opacity: 1; transform: none; filter: none; } }

  .sh-seg-trans {
    margin-top: 7px; display: flex; gap: 8px; align-items: flex-start;
    animation: shTransIn .5s ease both;
  }
  @keyframes shTransIn { from { opacity: 0; transform: translateY(3px); } to { opacity: 1; transform: none; } }
  .sh-seg-trans .tt { flex-shrink: 0; font-size: 9.5px; font-weight: 700; color: var(--accent-light); border: 1px solid var(--border); border-radius: 5px; padding: 2px 5px; margin-top: 3px; letter-spacing: .04em; }
  .sh-seg-trans .tx { font-size: 14.5px; line-height: 1.65; color: var(--sub); }
  .sh-translate-btn { font-family: var(--sans); font-size: 11px; font-weight: 600;
      color: var(--accent); background: #fff; border: 1px solid var(--border);
      border-radius: 999px; padding: 4px 12px; cursor: pointer; transition: all .15s; }
  .sh-translate-btn:hover { background: var(--bg-warm); border-color: var(--accent-light); }
  .sh-translate-btn:disabled { opacity: .5; cursor: wait; }

  /* active "pencil" line */
  .sh-active { position: relative; padding-left: 52px; margin-top: 4px; }
  .sh-active.shake { animation: shShake .4s; }
  @keyframes shShake { 10%,90% { transform: translateX(-1px); } 30%,70% { transform: translateX(2px); } 50% { transform: translateX(-2px); } }
  .sh-active-ts { position: absolute; left: 0; top: 10px; font-family: var(--mono); font-size: 11px; color: var(--accent); font-variant-numeric: tabular-nums; display: flex; align-items: center; }
  .sh-live-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--red); display: inline-block; margin-right: 4px; animation: shPulse 1.4s ease-in-out infinite; }
  .sh-live-dot.paused { background: var(--muted); animation: none; }
  @keyframes shPulse { 0%,100% { opacity: 1; } 50% { opacity: .25; } }
  .sh-draft {
    width: 100%; border: none; outline: none; background: transparent;
    font-family: var(--serif); font-style: italic; font-size: 16px; line-height: 1.75;
    color: var(--accent); caret-color: var(--accent); padding: 0;
  }
  .sh-draft::placeholder { color: var(--muted); font-style: italic; }
  .sh-hint { margin-top: 6px; font-size: 12px; color: var(--sub); display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
  .sh-hint kbd { font-size: 11px; background: #fff; border: 1px solid var(--border); border-bottom-width: 2px; border-radius: 5px; padding: 1px 6px; color: var(--text); }
  .sh-hint .reveal-count { color: var(--accent); font-weight: 600; }
  .sh-done-cta { margin: 22px 0 0 52px; }
  .sh-primary-btn {
    font-size: 13.5px; font-weight: 600; cursor: pointer; color: #fff;
    background: var(--accent); border: none; border-radius: 999px; padding: 10px 22px;
    box-shadow: var(--shadow-sm); transition: background .2s, transform .15s;
  }
  .sh-primary-btn:hover { background: #7c7066; transform: translateY(-1px); }

  /* beginner domain map */
  .sh-domain-panel {
    margin: -8px 0 24px; padding: 14px 16px;
    border: 1px solid var(--border-light); border-radius: var(--radius-sm);
    background: #fff; box-shadow: var(--shadow-sm);
  }
  .sh-domain-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .sh-domain-label { font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--accent-light); margin-right: 2px; }
  .sh-domain-select, .sh-domain-input {
    height: 32px; border: 1px solid var(--border); border-radius: var(--radius-xs);
    background: var(--bg); color: var(--text); font-size: 12.5px; outline: none;
    padding: 0 9px;
  }
  .sh-domain-input { width: min(180px, 100%); background: #fff; }
  .sh-domain-btn {
    height: 32px; border: none; border-radius: var(--radius-xs);
    background: var(--accent); color: #fff; font-size: 12.5px; font-weight: 700;
    padding: 0 13px; cursor: pointer; transition: background .15s, transform .15s;
  }
  .sh-domain-btn:hover { background: #7c7066; transform: translateY(-1px); }
  .sh-domain-btn:disabled { opacity: .55; cursor: wait; transform: none; }
  .sh-domain-cost { margin-left: auto; font-size: 11px; color: var(--muted); }
  .sh-domain-error { margin-top: 10px; font-size: 12.5px; color: var(--red); }
  .sh-domain-result { margin-top: 15px; border-top: 1px solid var(--border-light); padding-top: 14px; }
  .sh-domain-title { font-family: var(--serif); font-size: 21px; font-weight: 600; margin-bottom: 4px; }
  .sh-domain-summary { font-size: 13.5px; line-height: 1.65; color: var(--text); margin-bottom: 12px; }
  .sh-domain-section { margin-top: 14px; }
  .sh-domain-section h4 { font-size: 12px; color: var(--accent); margin-bottom: 7px; }
  .sh-domain-list { display: flex; flex-direction: column; gap: 7px; }
  .sh-domain-chip { font-size: 12.5px; line-height: 1.55; color: var(--sub); padding: 8px 10px; background: var(--bg); border-radius: var(--radius-xs); }
  .sh-domain-term { border: 1px solid var(--border-light); border-radius: var(--radius-sm); padding: 10px 11px; background: var(--bg); }
  .sh-domain-term b { font-family: var(--serif); font-size: 17px; color: var(--text); }
  .sh-domain-term p { margin: 5px 0 0; font-size: 12.5px; line-height: 1.58; color: var(--sub); }

  /* word popup */
  .sh-scrim { position: fixed; inset: 0; z-index: 40; }
  .sh-wordpop {
    position: fixed; z-index: 50; width: 264px; background: var(--card);
    border: 1px solid var(--border); border-radius: var(--radius-sm); box-shadow: var(--shadow-lg);
    padding: 14px 16px 15px; animation: shPopIn .16s ease both;
  }
  @keyframes shPopIn { from { opacity: 0; transform: translateY(5px) scale(.98); } to { opacity: 1; transform: none; } }
  .sh-wp-word { font-family: var(--serif); font-size: 21px; font-weight: 600; }
  .sh-wp-phon { font-family: var(--mono); font-size: 12.5px; color: var(--sub); margin-left: 7px; }
  .sh-wp-zh { font-size: 15px; margin-top: 7px; color: var(--text); }
  .sh-wp-en { font-size: 12.5px; line-height: 1.55; color: var(--sub); margin-top: 4px; }
  .sh-wp-tag { display: inline-block; font-size: 9.5px; font-weight: 700; letter-spacing: .05em; color: var(--accent); background: rgba(139,126,116,.1); border-radius: 5px; padding: 2px 6px; margin-top: 9px; }
  .sh-wp-add {
    margin-top: 11px; width: 100%; font-size: 12.5px; font-weight: 600;
    cursor: pointer; color: var(--accent); background: #fff; border: 1px solid var(--border);
    border-radius: var(--radius-xs); padding: 8px; transition: all .15s;
  }
  .sh-wp-add:hover { background: var(--bg-warm); border-color: var(--accent-light); }
  .sh-wp-add.added { color: var(--green); border-color: rgba(143,168,154,.5); background: rgba(143,168,154,.08); cursor: default; }

  /* toast */
  .sh-toast {
    position: fixed; bottom: 26px; left: 50%; transform: translateX(-50%);
    background: var(--text); color: #fff; font-size: 13px; padding: 9px 17px; border-radius: 999px;
    box-shadow: var(--shadow-lg); z-index: 60; animation: shToastIn .25s ease both;
  }
  @keyframes shToastIn { from { opacity: 0; transform: translate(-50%, 8px); } to { opacity: 1; transform: translate(-50%, 0); } }

  /* summary panel */
  .sh-summary-scrim { position: fixed; inset: 0; background: rgba(58,54,50,.28); backdrop-filter: blur(3px); z-index: 70; display: flex; align-items: center; justify-content: center; padding: 24px; animation: shFade .2s ease both; }
  @keyframes shFade { from { opacity: 0; } to { opacity: 1; } }
  .sh-summary {
    width: min(540px, 96vw); max-height: 90vh; overflow-y: auto; background: var(--card);
    border-radius: var(--radius); box-shadow: var(--shadow-lg); padding: 28px 30px 30px;
    animation: shPopIn .22s ease both;
  }
  .sh-sm-kicker { font-size: 11px; letter-spacing: .12em; text-transform: uppercase; color: var(--accent-light); font-weight: 600; }
  .sh-sm-title { font-family: var(--serif); font-size: 25px; font-weight: 600; margin: 4px 0 18px; }
  .sh-sm-stats { display: flex; gap: 10px; margin-bottom: 22px; }
  .sh-stat { flex: 1; background: var(--bg-warm); border-radius: var(--radius-sm); padding: 13px 14px; }
  .sh-stat .n { font-size: 26px; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1; }
  .sh-stat .n.green { color: #51705F; } .sh-stat .n.acc { color: var(--accent); } .sh-stat .n.org { color: #B58F4E; }
  .sh-stat .l { font-size: 11.5px; color: var(--sub); margin-top: 5px; }
  .sh-sm-sec-title { font-size: 12.5px; font-weight: 600; color: var(--text); margin: 4px 0 10px; display: flex; align-items: center; gap: 7px; }
  .sh-sm-sec-title .c { font-size: 11px; color: var(--sub); font-weight: 500; }
  .sh-learn { display: flex; flex-direction: column; gap: 8px; }
  .sh-learn-row { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); }
  .sh-learn-row .lw { font-family: var(--serif); font-size: 17px; font-weight: 600; }
  .sh-learn-row .lp { font-family: var(--mono); font-size: 11.5px; color: var(--sub); }
  .sh-learn-row .lz { font-size: 13px; color: var(--sub); margin-left: 2px; }
  .sh-learn-row .ladd { margin-left: auto; flex-shrink: 0; font-size: 11.5px; font-weight: 600; cursor: pointer; color: var(--accent); background: #fff; border: 1px solid var(--border); border-radius: 999px; padding: 5px 13px; transition: all .15s; }
  .sh-learn-row .ladd:hover { background: var(--bg-warm); }
  .sh-learn-row .ladd.added { color: var(--green); border-color: rgba(143,168,154,.5); cursor: default; }
  .sh-sm-foot { display: flex; gap: 10px; margin-top: 24px; }
  .sh-sm-foot .sh-primary-btn { flex: 1; }
  .sh-sm-foot .sh-ghost-btn { flex-shrink: 0; }

  /* ── Memory Palace ──────────────────── */
  .palace { width: 100vw; height: calc(100vh - 57px); position: relative; overflow: hidden;
      background: linear-gradient(145deg, #F6F4F1 0%, #EDE8E2 40%, #E8E2DA 100%); cursor: grab; }
  .palace.grabbing { cursor: grabbing; }
  .palace-inner { position: absolute; width: 3000px; height: 2000px; transform-origin: 0 0; }
  .palace-grid { position: absolute; inset: 0;
      background-image: radial-gradient(circle, var(--border) .5px, transparent .5px);
      background-size: 40px 40px; opacity: .3; pointer-events: none; }
  .palace-word { position: absolute; padding: 8px 16px; border-radius: 12px;
      background: var(--card); border: 1px solid var(--border-light);
      box-shadow: var(--shadow-sm); cursor: grab; user-select: none;
      transition: box-shadow .2s, transform .2s; font-size: 14px; font-weight: 600;
      color: var(--accent); white-space: nowrap; z-index: 1; }
  .palace-word:hover { box-shadow: var(--shadow-lg); transform: scale(1.05); z-index: 10; }
  .palace-word.dragging { box-shadow: var(--shadow-hover); transform: scale(1.08); z-index: 100; cursor: grabbing; opacity: .9; }
  .palace-word .pw-phonetic { font-size: 10px; color: var(--muted); font-weight: 400; font-style: italic; margin-left: 6px; }
  .palace-tooltip { position: fixed; background: var(--card); border: 1px solid var(--border);
      border-radius: 12px; padding: 12px 16px; box-shadow: var(--shadow-lg);
      max-width: 260px; pointer-events: none; z-index: 200; opacity: 0;
      transition: opacity .2s; font-size: 13px; line-height: 1.5; color: var(--text); }
  .palace-tooltip.show { opacity: 1; }
  .palace-tooltip .pt-word { font-weight: 700; color: var(--accent); margin-bottom: 4px; }
  .palace-tooltip .pt-def { color: var(--sub); white-space: pre-wrap; }
  .palace-zoom { position: absolute; bottom: 20px; right: 20px; display: flex; gap: 6px; z-index: 50; }
  .palace-zoom button { width: 36px; height: 36px; border-radius: 10px; border: 1px solid var(--border);
      background: var(--card); color: var(--sub); font-size: 18px; cursor: pointer;
      box-shadow: var(--shadow-sm); display: flex; align-items: center; justify-content: center; }
  .palace-zoom button:hover { color: var(--accent); box-shadow: var(--shadow-md); }
  .palace-count { position: absolute; top: 16px; left: 20px; font-size: 12px;
      color: var(--muted); z-index: 50; background: rgba(255,255,255,.7);
      backdrop-filter: blur(6px); padding: 6px 14px; border-radius: 8px; border: 1px solid var(--border-light); }

  /* ── Melt overlay ──────────────────── */
  .melt-overlay { position: fixed; inset: 0; z-index: 9999; display: flex;
      align-items: center; justify-content: center;
      background: rgba(246,244,241,.92); backdrop-filter: blur(20px);
      opacity: 0; transition: opacity .3s; pointer-events: none; }
  .melt-overlay.active { opacity: 1; pointer-events: auto; }
  .melt-word { font-size: 14vw; font-weight: 900; color: var(--accent);
      text-shadow: 0 0 60px rgba(139,126,116,.2); transition: all 1.5s ease-in; }
  .melt-word.melting { transform: translateY(40vh) scaleX(1.3) scaleY(0.1);
      opacity: 0; filter: blur(12px); color: var(--orange); }
  .melt-hint { position: absolute; bottom: 60px; font-size: 13px; color: var(--muted);
      opacity: 0; transition: opacity .5s .3s; }
  .melt-overlay.active .melt-hint { opacity: 1; }
</style>
</head>
<body>

<div class="melt-overlay" id="melt-overlay">
  <div class="melt-word" id="melt-word"></div>
  <div class="melt-hint">take a breath...</div>
</div>

<nav id="main-nav" style="display:none">
  <a class="logo" href="/" onclick="navTo(event,'/')">VocabLens</a>
  <a href="/" id="nav-home">Home</a>
  <a href="/notebook" id="nav-notebook">Notebook</a>
  <a href="/review" id="nav-review">Review</a>
  <a href="/palace" id="nav-palace">Palace</a>
  <a href="/shadow" id="nav-shadow">Shadow</a>
  <span class="user-badge" id="user-badge" onclick="doLogout()"></span>
</nav>

<div class="container" id="app"></div>

<script>
const API = '';
let currentUser = null;
let allWords = [];
let allSentences = [];
let dueWords = [];
let dictHistory = [];
let dictResults = [];

// ── Auth ──────────────────────────────
async function checkAuth() {
  const res = await fetch(API + '/api/auth/me');
  const data = await res.json();
  currentUser = data.user;
  updateNav();
  route();
}

function updateNav() {
  const nav = document.getElementById('main-nav');
  const badge = document.getElementById('user-badge');
  if (currentUser) {
    nav.style.display = 'flex';
    badge.textContent = currentUser.username + ' (logout)';
  } else {
    nav.style.display = 'none';
  }
}

function renderLogin() {
  document.getElementById('app').innerHTML = `
    <div class="auth-page">
      <div class="auth-card">
        <h2>Welcome back</h2>
        <div class="sub">Log in to your VocabLens account</div>
        <div class="auth-field"><label>Email</label><input type="email" id="login-email" autocomplete="email"></div>
        <div class="auth-field"><label>Password</label><input type="password" id="login-pass" autocomplete="current-password"
            onkeydown="if(event.key==='Enter')doLogin()"></div>
        <button class="auth-btn" onclick="doLogin()">Log In</button>
        <div class="auth-error" id="login-error"></div>
        <div class="auth-switch">Don't have an account? <a onclick="history.pushState(null,'','/register');route()">Sign up</a></div>
      </div>
    </div>`;
  setTimeout(() => { const el = document.getElementById('login-email'); if (el) el.focus(); }, 50);
}

function renderRegister() {
  document.getElementById('app').innerHTML = `
    <div class="auth-page">
      <div class="auth-card">
        <h2>Create account</h2>
        <div class="sub">Start building your vocabulary</div>
        <div class="auth-field"><label>Username</label><input type="text" id="reg-username" autocomplete="username"></div>
        <div class="auth-field"><label>Email</label><input type="email" id="reg-email" autocomplete="email"></div>
        <div class="auth-field"><label>Password</label><input type="password" id="reg-pass" autocomplete="new-password"
            onkeydown="if(event.key==='Enter')doRegister()"></div>
        <button class="auth-btn" onclick="doRegister()">Sign Up</button>
        <div class="auth-error" id="reg-error"></div>
        <div class="auth-switch">Already have an account? <a onclick="history.pushState(null,'','/login');route()">Log in</a></div>
      </div>
    </div>`;
  setTimeout(() => { const el = document.getElementById('reg-username'); if (el) el.focus(); }, 50);
}

async function doLogin() {
  const email = document.getElementById('login-email').value.trim();
  const password = document.getElementById('login-pass').value;
  const res = await fetch(API + '/api/auth/login', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ email, password }),
  });
  const data = await res.json();
  if (data.error) { document.getElementById('login-error').textContent = data.error; return; }
  currentUser = data.user;
  updateNav();
  history.pushState(null, '', '/');
  route();
}

async function doRegister() {
  const username = document.getElementById('reg-username').value.trim();
  const email = document.getElementById('reg-email').value.trim();
  const password = document.getElementById('reg-pass').value;
  const res = await fetch(API + '/api/auth/register', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ username, email, password }),
  });
  const data = await res.json();
  if (data.error) { document.getElementById('reg-error').textContent = data.error; return; }
  currentUser = data.user;
  updateNav();
  history.pushState(null, '', '/');
  route();
}

async function doLogout() {
  await fetch(API + '/api/auth/logout', { method: 'POST' });
  currentUser = null;
  allWords = [];
  updateNav();
  history.pushState(null, '', '/login');
  route();
}

// ── Router ──────────────────────────────
function navTo(e, href) { e.preventDefault(); history.pushState(null, '', href); route(); }
function route() {
  const path = location.pathname;
  if (!currentUser) {
    document.querySelectorAll('nav a').forEach(a => a.classList.remove('active'));
    if (path === '/register') renderRegister();
    else renderLogin();
    return;
  }
  document.querySelectorAll('nav a:not(.logo)').forEach(a => a.classList.toggle('active', a.getAttribute('href') === path));
  if (path === '/notebook') loadNotebook();
  else if (path === '/review') loadReview();
  else if (path === '/palace') loadPalace();
  else if (path === '/shadow') loadShadow();
  else loadHome();
}
window.addEventListener('popstate', route);
document.querySelectorAll('nav a:not(.logo)').forEach(a => {
  a.addEventListener('click', e => navTo(e, a.getAttribute('href')));
});

// ── Home ────────────────────────────────
function loadHome() {
  dictResults = [];
  renderHome();
  setTimeout(() => { const el = document.getElementById('dict-input'); if (el) el.focus(); }, 50);
}

function renderHome() {
  const q = (document.getElementById('dict-input') || {}).value || '';
  const wc = allWords.length || '...';
  let html = `
    <div class="home">
      <div class="home-title">VocabLens</div>
      <div class="home-sub">Your vocabulary, organized.</div>
      <div class="dict-search-home">
        <input type="text" id="dict-input" placeholder="Look up any word..."
               value="${esc(q)}" onkeydown="if(event.key==='Enter')dictLookup()" autocomplete="off">
        <button class="search-btn" onclick="dictLookup()">Search</button>
      </div>
      <div class="dict-results-home" id="dict-results-home">`;

  if (dictResults.length > 0) {
    for (const r of dictResults) {
      const phonHtml = r.phonetic ? `<span class="dict-phonetic">/${esc(r.phonetic)}/</span>` : '';
      const addCls = r.added ? 'dict-add-btn added' : 'dict-add-btn';
      const addTxt = r.added ? 'In Notebook' : '+ Add to Notebook';
      html += `
        <div class="dict-result">
          <div class="dict-word">${esc(r.word)} ${phonHtml}
            <button class="speak-btn" onclick="speak('${esc(r.word).replace(/'/g, "\\'")}')" style="font-size:20px">&#128266;</button>
          </div>
          ${r.def_zh ? `<div class="dict-section"><div class="dict-section-title">Chinese</div><div class="dict-section-body zh">${esc(r.def_zh)}</div></div>` : ''}
          ${r.def_en ? `<div class="dict-section"><div class="dict-section-title">English</div><div class="dict-section-body en">${esc(r.def_en)}</div></div>` : ''}
          ${r.extras && (r.extras.synonyms.length || r.extras.examples.length) ? `<div class="dict-extras">
            ${r.extras.synonyms.length ? `<div class="dict-section"><div class="dict-extras-title">Related Words</div><div class="dict-synonyms">${r.extras.synonyms.map(s => `<span class="dict-syn-chip" onclick="dictLookupWord('${esc(s).replace(/'/g, "\\'")}')">${esc(s)}</span>`).join('')}</div></div>` : ''}
            ${r.extras.examples.length ? `<div class="dict-section"><div class="dict-extras-title">Examples</div>${r.extras.examples.map(ex => `<div class="dict-example">${esc(ex)}</div>`).join('')}</div>` : ''}
          </div>` : ''}
          <button class="${addCls}" onclick="dictAdd('${esc(r.word).replace(/'/g, "\\'")}')" ${r.added?'disabled':''}>${addTxt}</button>
        </div>`;
    }
  }
  html += `</div>`;
  if (dictHistory.length > 0) {
    html += `<div class="dict-history"><div class="dict-history-title">Recent Lookups</div>
      <div class="dict-history-chips">${dictHistory.map(w => `<span class="dict-history-chip" onclick="dictLookupWord('${esc(w).replace(/'/g, "\\'")}')">${esc(w)}</span>`).join('')}</div></div>`;
  }
  html += `
      <div class="home-cards">
        <div class="home-card" onclick="history.pushState(null,'','/notebook');route()">
          <div class="home-card-icon"><span>&#128211;</span></div>
          <div class="home-card-title">Notebook</div>
          <div class="home-card-sub">${wc} words saved</div>
        </div>
        <div class="home-card review-card-home" onclick="history.pushState(null,'','/review');route()">
          <div class="home-card-icon"><span>&#128214;</span></div>
          <div class="home-card-title">Review</div>
          <div class="home-card-sub">Daily practice</div>
        </div>
        <div class="home-card" onclick="history.pushState(null,'','/shadow');route()">
          <div class="home-card-icon"><span>&#9835;</span></div>
          <div class="home-card-title">Shadow</div>
          <div class="home-card-sub">Listen, reveal, save</div>
        </div>
      </div>

      <div class="para-section">
        <div class="para-title">Paragraph Analysis</div>
        <div class="para-sub">Paste a paragraph to get deep analysis: background, meaning, sentence breakdown, vocabulary.</div>
        <textarea id="para-input" class="para-textarea" placeholder="Paste any English paragraph here..."></textarea>
        <button class="para-btn" onclick="analyzePararaph()">Analyze</button>
        <div id="para-result" class="para-result"></div>
      </div>

      <div style="width:100%;max-width:580px;margin-top:36px;background:var(--card);border:1px solid var(--border-light);border-radius:16px;padding:24px 28px;box-shadow:var(--shadow-md)">
        <div style="font-size:15px;font-weight:700;color:var(--text);margin-bottom:8px">Mac Desktop App</div>
        <div style="font-size:13px;color:var(--sub);line-height:1.7;margin-bottom:12px">
          Select any English word on your Mac and hold <b style="color:var(--accent)">Option</b> to see its definition instantly. Works in any app &mdash; browser, PDF, Word, Kindle, anything. Words are automatically saved to your Notebook.
        </div>
        <a href="https://github.com/Julia1230985/vocablens/releases" target="_blank"
           style="display:inline-block;background:var(--accent);color:#fff;border-radius:8px;padding:8px 18px;font-size:13px;font-weight:600;text-decoration:none;transition:all .2s">
          Download for Mac
        </a>
      </div>
    </div>`;
  document.getElementById('app').innerHTML = html;
}

async function dictLookup() {
  const input = document.getElementById('dict-input');
  const q = (input ? input.value : '').trim();
  if (!q) return;
  const words = q.split(/,/).map(w => w.trim()).filter(w => /^[a-zA-Z]/.test(w));
  if (words.length === 0) return;
  const res = await fetch(API + '/api/dictionary', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ words }),
  });
  if (res.status === 401) { currentUser = null; updateNav(); route(); return; }
  dictResults = await res.json();
  for (const w of words) {
    dictHistory = dictHistory.filter(h => h.toLowerCase() !== w.toLowerCase());
    dictHistory.unshift(w.toLowerCase());
  }
  if (dictHistory.length > 20) dictHistory = dictHistory.slice(0, 20);
  renderHome();
  for (const r of dictResults) {
    if (!r.extras) {
      fetch(API + '/api/extras/' + encodeURIComponent(r.word))
        .then(resp => resp.json()).then(data => { r.extras = data; renderHome(); }).catch(() => {});
    }
  }
}
function dictLookupWord(word) { document.getElementById('dict-input').value = word; dictLookup(); }
async function dictAdd(word) {
  await fetch(API + '/api/import', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ words: [word] }) });
  for (const r of dictResults) { if (r.word.toLowerCase() === word.toLowerCase()) r.added = true; }
  const wRes = await fetch(API + '/api/words'); allWords = await wRes.json(); renderHome();
}


async function analyzePararaph() {
  const input = document.getElementById('para-input');
  const result = document.getElementById('para-result');
  if (!input || !result) return;
  const text = input.value.trim();
  if (!text) return;

  result.innerHTML = '<div style="color:var(--sub);padding:20px 0">Analyzing...</div>';

  try {
    const res = await fetch(API + '/api/analyze-paragraph', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ text }),
    });
    const raw = await res.text();
    let data;
    try {
      data = JSON.parse(raw);
    } catch {
      const preview = raw.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 300);
      result.innerHTML = '<div style="color:var(--red);line-height:1.6">Server returned a web page instead of JSON. ' +
        'Status: ' + res.status + '. ' + esc(preview || 'Open Render Logs for details.') + '</div>';
      return;
    }
    if (!res.ok || data.error) {
      result.innerHTML = '<div style="color:var(--red)">' + esc(data.error || ('Request failed: ' + res.status)) + '</div>';
      return;
    }
    let md = esc(data.analysis)
      .replace(/^## (.+)$/gm, '<h3 class="para-h">$1</h3>')
      .replace(/^### (.+)$/gm, '<h4 class="para-h4">$1</h4>')
      .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
      .replace(/`(.+?)`/g, '<code>$1</code>')
      .replace(/^- (.+)$/gm, '<li>$1</li>')
      .replace(/^(\d+)\. (.+)$/gm, '<li><b>$1.</b> $2</li>')
      .replace(/\n\n/g, '<br><br>')
      .replace(/\n/g, '<br>');

    const saved = data.saved_words || [];
    const newCount = saved.filter(w => w.is_new).length;
    let savedMsg = '';
    if (saved.length > 0) {
      savedMsg = '<div class="para-saved-msg">' + saved.length + ' words saved to notebook' +
        (newCount < saved.length ? ' (' + (saved.length - newCount) + ' already existed)' : '') + '</div>';
    }

    const sentences = data.sentences || [];
    let sentHtml = '';
    if (sentences.length > 0) {
      sentHtml = '<div class="para-sentences"><h3 class="para-h">Sentences</h3>';
      for (let i = 0; i < sentences.length; i++) {
        const s = sentences[i];
        const en = s.en || '';
        const zh = s.zh || '';
        const analysis = s.analysis || '';
        const safeEn = esc(en).replace(/'/g, "\\'");
        const safeZh = esc(zh).replace(/'/g, "\\'");
        sentHtml += `
          <div class="para-sent-card">
            <div class="para-sent-en">${esc(en)}</div>
            <div class="para-sent-zh">${esc(zh)}</div>
            ${analysis ? '<div class="para-sent-analysis">' + esc(analysis) + '</div>' : ''}
            <button class="para-add-sent" onclick="paraSaveSentence(this,'${safeEn}','${safeZh}')">+ Save to Notebook</button>
          </div>`;
      }
      sentHtml += '</div>';
    }

    result.innerHTML = savedMsg + md + sentHtml;
  } catch (e) {
    result.innerHTML = '<div style="color:var(--red)">Error: ' + esc(e.message) + '</div>';
  }
}

async function paraSaveSentence(btn, sentence, translation) {
  btn.disabled = true;
  btn.textContent = '...';
  try {
    const res = await fetch(API + '/api/analyze-save-sentence', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ sentence, translation: translation || '' }),
    });
    if (!res.ok) throw new Error('Save failed');
    btn.textContent = 'Saved ✓';
    btn.classList.add('added');
  } catch { btn.textContent = 'Error'; }
}

// ── Notebook ────────────────────────────
let importPreview = [];
let importFile = null;
let importResult = '';
let importOpen = false;
let nbExtras = {};

async function loadNotebook() {
  const [wRes, sRes] = await Promise.all([fetch(API + '/api/words'), fetch(API + '/api/sentences')]);
  allWords = await wRes.json(); allSentences = await sRes.json();
  renderNotebook();
  const missing = allWords.filter(w => !nbExtras[w.word.toLowerCase()]).slice(0, 30);
  if (missing.length) {
    Promise.all(missing.map(w => fetch(API + '/api/extras/' + encodeURIComponent(w.word.toLowerCase()))
      .then(r => r.json()).then(data => { nbExtras[w.word.toLowerCase()] = data; })
      .catch(() => { nbExtras[w.word.toLowerCase()] = {examples:[], synonyms:[]}; })
    )).then(() => renderNotebook());
  }
}

function renderNotebook() {
  const q = (document.getElementById('search-input') || {}).value || '';
  let words = allWords, sentences = allSentences;
  if (q) {
    const ql = q.toLowerCase();
    words = words.filter(w => w.word.toLowerCase().includes(ql) || (w.definition_zh||'').includes(q));
    sentences = sentences.filter(s => (s.text||'').toLowerCase().includes(ql) || (s.translation||'').includes(q));
  }
  const total = allWords.length, sentCount = allSentences.length;
  const dueCount = allWords.filter(w => w.next_review <= new Date().toISOString().slice(0,10)).length;
  let html = `
    <div class="stats">
      <div class="stat"><div class="num">${total}</div><div class="label">Words</div></div>
      <div class="stat"><div class="num">${sentCount}</div><div class="label">Sentences</div></div>
      <div class="stat"><div class="num">${dueCount}</div><div class="label">Due Today</div></div>
    </div>
    <button class="import-toggle" onclick="toggleImport()">Import Words</button>
    <div class="import-section ${importOpen?'open':''}" id="import-section">${renderImportInner()}</div>
    <div class="toolbar"><input type="text" id="search-input" placeholder="Search words or definitions..." value="${q}" oninput="renderNotebook()"></div>`;
  if (words.length === 0 && !q) html += `<div class="empty">No words yet. Use Import above or the dictionary on the home page.</div>`;
  else if (words.length === 0) html += `<div class="empty">No matches.</div>`;
  else {
    html += `<table><thead><tr><th>Word</th><th>Definition</th><th>Examples</th><th>Added</th><th>Reviews</th><th></th></tr></thead><tbody>`;
    for (const w of words) {
      const phon = w.phonetic ? `<span class="phonetic">/${esc(w.phonetic)}/</span>` : '';
      const spk = `<button class="speak-btn" onclick="speak('${esc(w.word).replace(/'/g, "\\'")}')" title="Pronounce">&#128266;</button>`;
      const defEn = w.definition_en ? `<div class="def-en">${esc(w.definition_en)}</div>` : '';
      const ext = nbExtras[w.word.toLowerCase()];
      let extHtml = '<span style="color:var(--sub);font-size:12px">loading...</span>';
      if (ext) {
        const parts = [];
        if (ext.synonyms && ext.synonyms.length) parts.push('<div style="margin-bottom:4px"><span style="color:var(--sub);font-size:11px">Related: </span>' + ext.synonyms.map(s => `<span class="dict-syn-chip" onclick="dictLookupWord('${esc(s).replace(/'/g, "\\'")}')">${esc(s)}</span>`).join(' ') + '</div>');
        if (ext.examples && ext.examples.length) parts.push(ext.examples.map(ex => `<div class="dict-example" style="font-size:12px">${esc(ex)}</div>`).join(''));
        extHtml = parts.length ? parts.join('') : '<span style="color:var(--sub);font-size:12px">&mdash;</span>';
      }
      html += `<tr><td><div class="word-cell">${esc(w.word)} ${spk}</div>${phon}</td>
        <td><div class="def-zh">${esc(w.definition_zh)}</div>${defEn}</td>
        <td class="sentences-cell" style="max-width:320px">${extHtml}</td>
        <td style="color:var(--sub);font-size:13px">${w.created_at}</td>
        <td style="text-align:center">${w.review_count}</td>
        <td><button class="del-btn" onclick="deleteWord(${w.id})" title="Delete">&times;</button></td></tr>`;
    }
    html += `</tbody></table>`;
  }
  html += `<div class="section-title">Sentences <small>${sentences.length} captured</small></div>`;
  if (sentences.length === 0) html += `<div class="empty">No sentences yet.</div>`;
  else {
    for (const s of sentences) {
      const structHtml = s.structure ? `<div class="sent-structure">${esc(s.structure)}</div>` : '';
      const trHtml = s.translation ? `<div class="sent-translation">${esc(s.translation)}</div>` : '';
      html += `<div class="sent-card"><button class="del-btn" onclick="deleteSentence(${s.id})">&times;</button>
        <div class="sent-text">${esc(s.text)}</div>${structHtml}${trHtml}<div class="sent-meta">${s.created_at}</div></div>`;
    }
  }
  document.getElementById('app').innerHTML = html;
  wireImportDropArea();
}

function toggleImport() { importOpen = !importOpen; const el = document.getElementById('import-section'); if (el) el.classList.toggle('open', importOpen); }
function renderImportInner() {
  const text = (document.getElementById('import-text') || {}).value || '';
  let h = `<div class="import-methods"><div class="import-box"><h3>Paste Words</h3>
    <textarea id="import-text" placeholder="apple&#10;banana&#10;curious">${esc(text)}</textarea>
    <div class="import-hint">One word per line, comma / space separated.</div></div>
    <div class="import-box"><h3>Upload File</h3>
    <div class="file-upload-area" id="file-drop-area"><input type="file" accept=".txt,.pdf,.docx,.doc,.csv" onchange="onFileSelect(event)">
    <div class="file-upload-icon">&#128196;</div><div class="file-upload-label">Drop or <b>browse</b></div>
    <div class="import-hint">Supports .txt, .pdf, .docx, .csv</div>
    ${importFile ? `<div class="file-name">${esc(importFile)}</div>` : ''}</div></div></div>
    <div class="import-actions"><button class="btn-parse" onclick="parseImport()">Parse Words</button>
    ${importPreview.length > 0 ? `<button class="btn-import" onclick="doImport()">Import Selected (${importPreview.filter(w=>w.checked).length})</button>` : ''}</div>`;
  if (importResult) h += `<div class="import-result">${importResult}</div>`;
  if (importPreview.length > 0) {
    h += `<div class="import-preview"><div class="select-actions"><button onclick="importSelectAll(true)">All</button><button onclick="importSelectAll(false)">None</button><button onclick="importSelectNew()">New Only</button></div>
      <table><thead><tr><th class="cb"></th><th>Word</th><th>Phonetic</th><th>Chinese</th><th>Status</th></tr></thead><tbody>`;
    for (let i = 0; i < importPreview.length; i++) {
      const w = importPreview[i];
      h += `<tr><td class="cb"><input type="checkbox" ${w.checked?'checked':''} onchange="importToggle(${i},this.checked)"></td>
        <td style="font-weight:600;color:var(--accent)">${esc(w.word)}</td>
        <td class="phonetic">${w.phonetic?'/'+esc(w.phonetic)+'/':''}</td>
        <td>${esc((w.def_zh||'').split('\n')[0].slice(0,50))}</td>
        <td>${w.exists?'<span class="status-exists">exists</span>':'<span class="status-new">new</span>'}</td></tr>`;
    }
    h += `</tbody></table></div>`;
  }
  return h;
}
function wireImportDropArea() {
  const da = document.getElementById('file-drop-area'); if (!da) return;
  da.addEventListener('dragover', e => { e.preventDefault(); da.classList.add('dragover'); });
  da.addEventListener('dragleave', () => da.classList.remove('dragover'));
  da.addEventListener('drop', e => { e.preventDefault(); da.classList.remove('dragover'); if (e.dataTransfer.files.length) handleFile(e.dataTransfer.files[0]); });
}
function onFileSelect(e) { if (e.target.files.length) handleFile(e.target.files[0]); }
async function handleFile(file) {
  importFile = file.name; const fd = new FormData(); fd.append('file', file);
  const res = await fetch(API + '/api/import/file', { method: 'POST', body: fd });
  const data = await res.json(); if (data.error) { alert(data.error); return; }
  document.getElementById('import-text').value = data.words.join('\n'); renderNotebook();
}
async function parseImport() {
  const text = (document.getElementById('import-text') || {}).value || '';
  if (!text.trim()) return alert('Paste some words or upload a file first.');
  const res = await fetch(API + '/api/import/parse', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ text }) });
  importPreview = await res.json(); importPreview.forEach(w => w.checked = !w.exists); importResult = ''; renderNotebook();
}
function importToggle(i, c) { importPreview[i].checked = c; renderNotebook(); }
function importSelectAll(c) { importPreview.forEach(w => w.checked = c); renderNotebook(); }
function importSelectNew() { importPreview.forEach(w => w.checked = !w.exists); renderNotebook(); }
async function doImport() {
  const words = importPreview.filter(w => w.checked).map(w => w.word);
  if (!words.length) return alert('No words selected.');
  const res = await fetch(API + '/api/import', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ words }) });
  const data = await res.json();
  importResult = `Imported ${data.imported} word${data.imported!==1?'s':''}` + (data.skipped ? `, ${data.skipped} existed` : '');
  importPreview = []; loadNotebook();
}
async function deleteWord(id) { if (!confirm('Delete this word?')) return; await fetch(API+'/api/words/'+id,{method:'DELETE'}); loadNotebook(); }
async function deleteSentence(id) { if (!confirm('Delete this sentence?')) return; await fetch(API+'/api/sentences/'+id,{method:'DELETE'}); loadNotebook(); }

// ── Zen Review ──────────────────────────
let zenQueue = [], zenDone = 0, zenTotal = 0, zenFadeTimer = null;
let _zenCanvasActive = false, _zenMicActive = false, _zenRecognition = null;

async function loadReview() {
  const res = await fetch(API + '/api/due'); dueWords = await res.json();
  zenQueue = [...dueWords]; zenDone = 0; zenTotal = dueWords.length; renderZenReview();
}

function renderZenReview() {
  if (zenFadeTimer) { clearTimeout(zenFadeTimer); zenFadeTimer = null; }
  _zenCanvasActive = false; _zenMicActive = false;
  if (zenTotal === 0) { document.getElementById('app').innerHTML = `<div class="zen"><div class="zen-done"><div class="icon">~</div><div class="title">No words due today</div><div class="sub">Import some words or come back tomorrow.</div></div></div>`; return; }
  if (zenQueue.length === 0) { document.getElementById('app').innerHTML = `<div class="zen"><div class="zen-done"><div class="icon">~</div><div class="title">All done</div><div class="sub">${zenTotal} word${zenTotal>1?'s':''} reviewed.</div></div></div>`; return; }
  const w = zenQueue[0]; const pct = Math.round((zenDone / zenTotal) * 100);
  const phon = w.phonetic ? `/${esc(w.phonetic)}/` : '';
  document.getElementById('app').innerHTML = `
    <div class="zen">
      <div class="zen-progress"><div class="zen-progress-bar"><div class="zen-progress-fill" style="width:${pct}%"></div></div><div class="zen-progress-label">${zenDone} / ${zenTotal}</div></div>
      <div class="zen-card" id="zen-card">
        <div class="zen-word">${esc(w.word)}</div><div class="zen-phonetic">${phon}</div>
        <button class="zen-speak" onclick="speak('${esc(w.word).replace(/'/g, "\\'")}')" title="Listen">&#9835;</button>
        <div class="zen-def-area" id="zen-def-area"><div class="zen-def" id="zen-def">${esc(w.definition_zh||'')}</div><div class="zen-def-hint">hold to peek</div></div>
        <div class="zen-actions">
          <button class="zen-act-btn" id="zen-mic-btn" onclick="zenToggleMic()" title="Shadow Read">&#9834;<span class="label">read</span></button>
          <button class="zen-act-btn" id="zen-pen-btn" onclick="zenToggleCanvas()" title="Air Write">&#9998;<span class="label">write</span></button>
        </div>
        <div class="zen-mic-feedback" id="zen-mic-feedback"></div>
        <div class="zen-canvas-wrap" id="zen-canvas-wrap"><button class="zen-canvas-close" onclick="zenToggleCanvas()">&#10005;</button>
          <canvas id="zen-canvas" width="400" height="240"></canvas><div class="zen-canvas-hint">trace the word</div>
          <div class="zen-canvas-word" id="zen-canvas-word">${esc(w.word)}</div></div>
      </div>
      <div class="zen-nav"><button class="zen-btn zen-btn-again" onclick="zenNext(false)">Again</button><button class="zen-btn zen-btn-know" onclick="zenNext(true)">Know</button></div>
    </div>`;
  setTimeout(() => speak(w.word), 300);
  zenFadeTimer = setTimeout(() => { const el = document.getElementById('zen-def'); if (el) el.classList.add('fading'); }, 1500);
  const defArea = document.getElementById('zen-def-area');
  if (defArea) {
    let pressTimer = null;
    defArea.addEventListener('mousedown', () => { pressTimer = setTimeout(() => { const d = document.getElementById('zen-def'); if (d) d.classList.add('peeking'); }, 400); });
    defArea.addEventListener('mouseup', () => { clearTimeout(pressTimer); const d = document.getElementById('zen-def'); if (d) d.classList.remove('peeking'); });
    defArea.addEventListener('mouseleave', () => { clearTimeout(pressTimer); const d = document.getElementById('zen-def'); if (d) d.classList.remove('peeking'); });
  }
  document.onkeydown = (e) => {
    if (e.key === 'ArrowRight' || e.key === ' ') { e.preventDefault(); zenNext(true); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); zenNext(false); }
  };
}

function zenNext(known) {
  if (zenQueue.length === 0) return;
  const w = zenQueue.shift();
  if (known) { zenDone++; fetch(API+'/api/review/'+w.id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({review_count:w.review_count})}); }
  else { const pos = Math.max(0, zenQueue.length - 2); zenQueue.splice(pos, 0, w); }
  if (_zenRecognition) { try { _zenRecognition.stop(); } catch(e){} _zenRecognition = null; }
  _zenMicActive = false; renderZenReview();
}

function zenToggleMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { document.getElementById('zen-mic-feedback').textContent = 'Not supported'; return; }
  const btn = document.getElementById('zen-mic-btn'), fb = document.getElementById('zen-mic-feedback');
  if (!zenQueue.length) return;
  const target = zenQueue[0].word.toLowerCase();
  if (_zenMicActive) { if (_zenRecognition) try{_zenRecognition.stop();}catch(e){} _zenMicActive=false; btn.classList.remove('active'); fb.textContent=''; return; }
  _zenMicActive = true; btn.classList.add('active'); speak(target);
  fb.textContent = 'listening...'; fb.className = 'zen-mic-feedback listening';
  setTimeout(() => {
    const r = new SR(); r.lang='en-US'; r.interimResults=false; r.maxAlternatives=3; _zenRecognition=r;
    r.onresult = (ev) => {
      let m=false; for(let i=0;i<ev.results[0].length;i++){const h=ev.results[0][i].transcript.toLowerCase().trim();if(h===target||h.includes(target)){m=true;break;}}
      const heard=ev.results[0][0].transcript.toLowerCase().trim();
      if(m){fb.textContent='perfect';fb.className='zen-mic-feedback match';}else{fb.textContent=`heard "${heard}"`;fb.className='zen-mic-feedback partial';}
      btn.classList.remove('active');_zenMicActive=false;
    };
    r.onerror=()=>{fb.textContent='try again';fb.className='zen-mic-feedback partial';btn.classList.remove('active');_zenMicActive=false;};
    r.onend=()=>{_zenMicActive=false;btn.classList.remove('active');};
    r.start();
  }, 800);
}

function zenToggleCanvas() {
  const wrap = document.getElementById('zen-canvas-wrap'); if (!wrap) return;
  _zenCanvasActive = !_zenCanvasActive;
  wrap.classList.toggle('active', _zenCanvasActive);
  document.getElementById('zen-pen-btn').classList.toggle('active', _zenCanvasActive);
  if (_zenCanvasActive) {
    const canvas = document.getElementById('zen-canvas'), ctx = canvas.getContext('2d');
    ctx.clearRect(0,0,canvas.width,canvas.height);
    document.getElementById('zen-canvas-word').classList.remove('show');
    let drawing=false, fadeTimeout=null;
    ctx.strokeStyle='#8B7E74';ctx.lineWidth=3;ctx.lineCap='round';ctx.lineJoin='round';
    const gp=(e)=>{const r=canvas.getBoundingClientRect();return[e.clientX-r.left,e.clientY-r.top];};
    canvas.onmousedown=(e)=>{drawing=true;const[x,y]=gp(e);ctx.beginPath();ctx.moveTo(x,y);if(fadeTimeout)clearTimeout(fadeTimeout);};
    canvas.onmousemove=(e)=>{if(!drawing)return;const[x,y]=gp(e);ctx.lineTo(x,y);ctx.stroke();};
    canvas.onmouseup=()=>{drawing=false;fadeTimeout=setTimeout(()=>{document.getElementById('zen-canvas-word').classList.add('show');},1500);};
    canvas.onmouseleave=()=>{drawing=false;};
  }
}

// ── Memory Palace ──────────────────────
let palaceWords=[], palaceScale=1, palaceOffset={x:0,y:0}, _palacePanning=false, _palacePanStart={x:0,y:0}, _palaceDragging=null;

async function loadPalace() {
  const res = await fetch(API+'/api/palace'); palaceWords = await res.json();
  palaceScale=1; palaceOffset={x:0,y:0}; renderPalace();
}
function renderPalace() {
  let wordEls = '';
  for (const w of palaceWords) {
    const phon = w.phonetic ? `<span class="pw-phonetic">/${esc(w.phonetic)}/</span>` : '';
    wordEls += `<div class="palace-word" id="pw-${w.id}" style="left:${w.x}%;top:${w.y}%"
      data-id="${w.id}" data-def="${esc(w.definition_zh).replace(/"/g,'&quot;')}" data-word="${esc(w.word)}"
      onmousedown="palaceWordDown(event,${w.id})" onmouseenter="palaceShowTip(event,${w.id})" onmouseleave="palaceHideTip()">
      ${esc(w.word)}${phon}</div>`;
  }
  document.getElementById('app').innerHTML = `
    <div class="palace" id="palace" onmousedown="palacePanDown(event)" onmousemove="palaceMouseMove(event)" onmouseup="palaceMouseUp(event)" onwheel="palaceWheel(event)">
      <div class="palace-inner" id="palace-inner" style="transform:scale(${palaceScale}) translate(${palaceOffset.x}px,${palaceOffset.y}px)">
        <div class="palace-grid"></div>${wordEls}</div>
      <div class="palace-count">${palaceWords.length} words</div>
      <div class="palace-zoom"><button onclick="palaceZoom(1)">+</button><button onclick="palaceZoom(-1)">&minus;</button></div>
    </div>
    <div class="palace-tooltip" id="palace-tooltip"><div class="pt-word"></div><div class="pt-def"></div></div>`;
}
function palaceWordDown(e,id){e.stopPropagation();_palaceDragging={id,startX:e.clientX,startY:e.clientY,moved:false};const el=document.getElementById('pw-'+id);if(el)el.classList.add('dragging');}
function palacePanDown(e){if(_palaceDragging)return;_palacePanning=true;_palacePanStart={x:e.clientX-palaceOffset.x*palaceScale,y:e.clientY-palaceOffset.y*palaceScale};document.getElementById('palace').classList.add('grabbing');}
function palaceMouseMove(e){
  if(_palaceDragging){const d=_palaceDragging,dx=(e.clientX-d.startX)/palaceScale,dy=(e.clientY-d.startY)/palaceScale;if(Math.abs(dx)>3||Math.abs(dy)>3)d.moved=true;if(!d.moved)return;
    const el=document.getElementById('pw-'+d.id),c=document.getElementById('palace-inner');if(!el||!c)return;const r=c.getBoundingClientRect();
    el.style.left=Math.max(1,Math.min(98,((e.clientX-r.left)/r.width)*100))+'%';el.style.top=Math.max(1,Math.min(98,((e.clientY-r.top)/r.height)*100))+'%';palaceHideTip();}
  else if(_palacePanning){palaceOffset.x=(e.clientX-_palacePanStart.x)/palaceScale;palaceOffset.y=(e.clientY-_palacePanStart.y)/palaceScale;
    const i=document.getElementById('palace-inner');if(i)i.style.transform=`scale(${palaceScale}) translate(${palaceOffset.x}px,${palaceOffset.y}px)`;}
}
function palaceMouseUp(e){
  if(_palaceDragging){const d=_palaceDragging,el=document.getElementById('pw-'+d.id);if(el)el.classList.remove('dragging');
    if(d.moved){const c=document.getElementById('palace-inner');if(c){const r=c.getBoundingClientRect();const x=Math.max(1,Math.min(98,((e.clientX-r.left)/r.width)*100)),y=Math.max(1,Math.min(98,((e.clientY-r.top)/r.height)*100));
      fetch(API+'/api/palace/'+d.id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({x,y})});const pw=palaceWords.find(w=>w.id===d.id);if(pw){pw.x=x;pw.y=y;}}}
    _palaceDragging=null;}
  if(_palacePanning){_palacePanning=false;document.getElementById('palace').classList.remove('grabbing');}
}
function palaceWheel(e){e.preventDefault();palaceScale=Math.max(.3,Math.min(3,palaceScale+(e.deltaY>0?-.1:.1)));const i=document.getElementById('palace-inner');if(i)i.style.transform=`scale(${palaceScale}) translate(${palaceOffset.x}px,${palaceOffset.y}px)`;}
function palaceZoom(d){palaceScale=Math.max(.3,Math.min(3,palaceScale+d*.2));const i=document.getElementById('palace-inner');if(i)i.style.transform=`scale(${palaceScale}) translate(${palaceOffset.x}px,${palaceOffset.y}px)`;}
function palaceShowTip(e,id){if(_palaceDragging)return;const w=palaceWords.find(p=>p.id===id);if(!w)return;const t=document.getElementById('palace-tooltip');t.querySelector('.pt-word').textContent=w.word;t.querySelector('.pt-def').textContent=(w.definition_zh||'').split('\n').slice(0,3).join('\n');t.style.left=(e.clientX+16)+'px';t.style.top=(e.clientY-10)+'px';t.classList.add('show');}
function palaceHideTip(){const t=document.getElementById('palace-tooltip');if(t)t.classList.remove('show');}


// ── Shadow Listening ────────────────────
let shSegments = [];      // [{start, end, text, words:[{raw,norm,start,is_stop,is_hard}]}]
let shDuration = 0;
let shRevealed = 0;       // # words printed so far
let shCaught = {};         // wordIdx -> true
let shBlocks = [];         // [{from, to, translation}] — one per Enter press
let shKw = '';
let shPhase = 'setup';
let shManualPaste = false;
let shInputMode = 'youtube'; // youtube | upload | manual
let shVideoId = null;
let shLocalVideoUrl = '';
let shLocalVideoName = '';
let shLocalMediaKind = 'video';
let shLocalVideoScaled = false;
let shVideoTitle = '';
let shVideoChannel = '';
let shPlayer = null;       // YouTube IFrame player
let shTimePoll = null;
let shPlaying = false;
let shTime = 0;            // current playhead (s)
let shNotebook = [];       // [norm] words added to notebook this session
let shPopup = null;        // {norm, raw, x, y}
let shToastTimer = null;
let shShakeTimer = null;
let shDomainPreset = 'auto';
let shDomainCustom = '';
let shDomainResult = null;
let shDomainLoading = false;
let shDomainError = '';
let shFallbackYoutubeUrl = '';
const SH_LOCAL_BRIDGE = 'http://127.0.0.1:8765/api/shadow/transcript';

// Flat word list derived from shSegments
function shAllWords() {
  const out = [];
  for (const seg of shSegments) for (const w of seg.words) out.push(w);
  return out;
}

function shFmt(sec) {
  sec = Math.max(0, Math.floor(sec));
  const m = Math.floor(sec / 60);
  const s = String(sec % 60).padStart(2, '0');
  return m + ':' + s;
}

// Does a revealed word match one of the typed keywords? (loose stem match)
function shMatched(norm, kwSet) {
  if (!norm) return false;
  if (kwSet.has(norm)) return true;
  for (const kw of kwSet) {
    if (kw.length >= 4 && (norm.startsWith(kw) || kw.startsWith(norm))) return true;
  }
  return false;
}

function shTranscriptText() {
  return shSegments.map(seg => seg.text || seg.words.map(w => w.raw).join(' ')).join('\n');
}

function shSetMode(mode) {
  shInputMode = mode;
  shManualPaste = mode !== 'youtube';
  renderShadow();
}

function shModeClass(mode) {
  return shInputMode === mode ? ' active' : '';
}

function shClearLocalVideo() {
  if (shLocalVideoUrl) URL.revokeObjectURL(shLocalVideoUrl);
  shLocalVideoUrl = '';
  shLocalVideoName = '';
  shLocalMediaKind = 'video';
  shLocalVideoScaled = false;
}

function shDomainSelected(value) {
  return shDomainPreset === value ? ' selected' : '';
}

function shDomainResultHtml() {
  if (shDomainLoading) {
    return '<div class="sh-domain-result"><div class="sh-domain-summary">Building a beginner map...</div></div>';
  }
  if (shDomainError) {
    return '<div class="sh-domain-error">' + esc(shDomainError) + '</div>';
  }
  const r = shDomainResult;
  if (!r) return '';

  const chips = (items) => (items || []).slice(0, 6)
    .map(x => '<div class="sh-domain-chip">' + esc(x) + '</div>').join('');
  const terms = (r.key_terms || []).slice(0, 8).map(t => (
    '<div class="sh-domain-term"><b>' + esc(t.term || '') + '</b>' +
    '<p>' + esc(t.plain_meaning || '') + '</p>' +
    '<p><b>Why:</b> ' + esc(t.why_it_matters || '') + '</p>' +
    '<p><b>In this video:</b> ' + esc(t.video_context || '') + '</p>' +
    (t.chinese ? '<p>' + esc(t.chinese) + '</p>' : '') +
    '</div>'
  )).join('');
  const concepts = (r.concepts || []).slice(0, 4).map(c => (
    '<div class="sh-domain-term"><b>' + esc(c.concept || '') + '</b>' +
    '<p>' + esc(c.explanation || '') + '</p>' +
    '<p><b>Analogy:</b> ' + esc(c.analogy || '') + '</p></div>'
  )).join('');
  const quiz = (r.quiz || []).slice(0, 3).map(q => (
    '<div class="sh-domain-chip"><b>Q:</b> ' + esc(q.question || '') +
    '<br><b>A:</b> ' + esc(q.answer || '') + '</div>'
  )).join('');

  return '<div class="sh-domain-result">' +
    '<div class="sh-domain-title">' + esc(r.domain || 'Domain map') + '</div>' +
    '<div class="sh-domain-summary">' + esc(r.beginner_summary || '') + '</div>' +
    '<div class="sh-domain-section"><h4>Big picture</h4><div class="sh-domain-chip">' + esc(r.big_picture || '') + '</div></div>' +
    (chips(r.must_know_first) ? '<div class="sh-domain-section"><h4>Know first</h4><div class="sh-domain-list">' + chips(r.must_know_first) + '</div></div>' : '') +
    (terms ? '<div class="sh-domain-section"><h4>Terms in this video</h4><div class="sh-domain-list">' + terms + '</div></div>' : '') +
    (concepts ? '<div class="sh-domain-section"><h4>Core concepts</h4><div class="sh-domain-list">' + concepts + '</div></div>' : '') +
    (chips(r.common_confusions) ? '<div class="sh-domain-section"><h4>Common confusion</h4><div class="sh-domain-list">' + chips(r.common_confusions) + '</div></div>' : '') +
    (chips(r.learning_path) ? '<div class="sh-domain-section"><h4>Learning path</h4><div class="sh-domain-list">' + chips(r.learning_path) + '</div></div>' : '') +
    (quiz ? '<div class="sh-domain-section"><h4>Quick check</h4><div class="sh-domain-list">' + quiz + '</div></div>' : '') +
    '</div>';
}

function shDomainPanelHtml() {
  const custom = esc(shDomainCustom).replace(/"/g, '&quot;');
  return `
    <div class="sh-domain-panel" onclick="event.stopPropagation()">
      <div class="sh-domain-bar">
        <span class="sh-domain-label">Deep map</span>
        <select class="sh-domain-select" onchange="shDomainPreset=this.value">
          <option value="auto"${shDomainSelected('auto')}>Auto</option>
          <option value="financial markets"${shDomainSelected('financial markets')}>Financial markets</option>
          <option value="AI"${shDomainSelected('AI')}>AI</option>
          <option value="hardware"${shDomainSelected('hardware')}>Hardware</option>
          <option value="business"${shDomainSelected('business')}>Business</option>
        </select>
        <input class="sh-domain-input" value="${custom}" placeholder="custom domain"
               oninput="shDomainCustom=this.value">
        <button class="sh-domain-btn" onclick="shAnalyzeDomain(this)" ${shDomainLoading ? 'disabled' : ''}>
          ${shDomainLoading ? 'Analyzing...' : 'Explain for beginner'}
        </button>
        <span class="sh-domain-cost">uses gpt-5.4-nano, capped</span>
      </div>
      ${shDomainResultHtml()}
    </div>`;
}

async function shAnalyzeDomain(btn) {
  const transcript = shTranscriptText();
  if (!transcript.trim()) {
    shDomainError = 'No transcript loaded yet.';
    shRenderSurface();
    return;
  }
  shDomainLoading = true;
  shDomainError = '';
  shDomainResult = null;
  shRenderSurface();

  const domain = (shDomainCustom.trim() || shDomainPreset || 'auto');
  try {
    const res = await fetch(API + '/api/shadow/domain-analysis', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        domain,
        title: shVideoTitle,
        transcript,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Domain analysis failed');
    shDomainResult = data;
  } catch (e) {
    shDomainError = e.message || 'Domain analysis failed';
  } finally {
    shDomainLoading = false;
    shRenderSurface();
  }
}

async function loadShadow() {
  if (shPhase !== 'active') {
    shPhase = 'setup';
    shSegments = []; shDuration = 0; shRevealed = 0; shCaught = {}; shBlocks = [];
    shBatch = { from: 0, to: 0 }; shKw = ''; shVideoId = null;
    shClearLocalVideo();
    shVideoTitle = ''; shVideoChannel = ''; shPlaying = false; shTime = 0;
    shNotebook = []; shPopup = null; shTranslations = {};
    shDomainPreset = 'auto'; shDomainCustom = ''; shDomainResult = null;
    shDomainLoading = false; shDomainError = '';
    if (shTimePoll) { clearInterval(shTimePoll); shTimePoll = null; }
  }
  renderShadow();
}

function renderShadow() {
  if (shPhase === 'active') renderShadowActive();
  else renderShadowSetup();
}

// ── Setup ──
function renderShadowSetup() {
  document.getElementById('app').innerHTML = `
    <div class="shadow-setup">
      <h2>Shadow Listening</h2>
      <div class="sub">Use YouTube, upload a local video/audio file, or practice from a transcript.</div>
      <div class="shadow-mode-tabs">
        <button class="shadow-mode-tab${shModeClass('youtube')}" onclick="shSetMode('youtube')">YouTube</button>
        <button class="shadow-mode-tab${shModeClass('upload')}" onclick="shSetMode('upload')">Upload media</button>
        <button class="shadow-mode-tab${shModeClass('manual')}" onclick="shSetMode('manual')">Transcript only</button>
      </div>
      ${shInputMode === 'youtube' ? `
      <div class="shadow-url-area">
        <input type="text" id="sh-url" placeholder="https://youtube.com/watch?v=..."
               onkeydown="if(event.key==='Enter')shStart()" autocomplete="off">
      </div>` : ''}
      ${shInputMode === 'upload' ? `
        <div class="shadow-file-box">
          <input type="file" id="sh-video-file" accept="video/mp4,video/webm,video/quicktime,video/*,audio/mp4,audio/x-m4a,audio/aac,audio/mpeg,audio/*,.m4a,.mp3,.aac">
          <div class="shadow-file-hint">Choose a local MP4, MOV, WebM, M4A, MP3, or AAC. The file stays in your browser. Paste the transcript below so Shadow can reveal words while it plays.</div>
        </div>
        <div class="shadow-input-area">
          <textarea id="sh-manual" placeholder="Paste this media file's transcript here..." style="min-height:160px"></textarea>
        </div>` : ''}
      ${shInputMode === 'manual' ? `
        <div class="shadow-input-area" style="margin-top:12px">
          <textarea id="sh-manual" placeholder="Paste transcript here..." style="min-height:140px"></textarea>
        </div>` : ''}
      <div class="shadow-actions" style="margin-top:16px">
        <button class="shadow-btn shadow-btn-primary" onclick="shStart()">Start</button>
      </div>
    </div>`;
  const inp = document.getElementById(shInputMode === 'youtube' ? 'sh-url' : 'sh-manual');
  if (inp) inp.focus();
}

function shRenderYoutubeTranscriptFallback(url, message) {
  shFallbackYoutubeUrl = url || '';
  document.getElementById('app').innerHTML = `
    <div class="shadow-setup">
      <h2>Shadow Listening</h2>
      <div class="sub">YouTube blocked cloud transcript fetching for this video, but you can still watch the video here and use Shadow with a pasted transcript.</div>
      <div class="shadow-file-box" style="border-style:solid;background:var(--red-bg);border-color:rgba(196,128,122,.28)">
        <div style="font-size:13px;color:var(--text);line-height:1.6">${esc(message || 'Transcript fetch was blocked by YouTube.')}</div>
      </div>
      <div class="shadow-url-area">
        <input type="text" id="sh-url-fallback" value="${esc(shFallbackYoutubeUrl).replace(/"/g, '&quot;')}" autocomplete="off">
      </div>
      <div class="shadow-input-area">
        <textarea id="sh-fallback-transcript" placeholder="Paste the YouTube transcript here, then start Shadow..." style="min-height:210px"></textarea>
      </div>
      <div class="shadow-actions" style="margin-top:16px">
        <button class="shadow-btn shadow-btn-primary" onclick="shStartYoutubeWithTranscript()">Start with pasted transcript</button>
        <button class="shadow-btn shadow-btn-secondary" onclick="renderShadowSetup()">Back</button>
      </div>
    </div>`;
  const inp = document.getElementById('sh-fallback-transcript');
  if (inp) inp.focus();
}

function shStartYoutubeWithTranscript() {
  const urlEl = document.getElementById('sh-url-fallback');
  const textEl = document.getElementById('sh-fallback-transcript');
  const url = urlEl ? urlEl.value.trim() : shFallbackYoutubeUrl;
  const text = textEl ? textEl.value.trim() : '';
  if (!url || !text) return alert('Paste the transcript first.');
  shStartFromPayload({ url, text }, 'youtube');
}

async function shStart() {
  const urlEl = document.getElementById('sh-url');
  const manualEl = document.getElementById('sh-manual');
  const fileEl = document.getElementById('sh-video-file');
  const url = urlEl ? urlEl.value.trim() : '';
  const text = manualEl ? manualEl.value.trim() : '';
  const videoFile = fileEl && fileEl.files && fileEl.files.length ? fileEl.files[0] : null;
  if (shInputMode === 'youtube' && !url) return;
  if (shInputMode === 'manual' && !text) return;
  if (shInputMode === 'upload' && (!videoFile || !text)) {
    alert('Choose a media file and paste its transcript first.');
    return;
  }

  document.getElementById('app').innerHTML = `
    <div class="shadow-setup" style="text-align:center;padding-top:100px">
      <div style="font-size:16px;color:var(--sub)">Loading transcript...</div>
    </div>`;

  try {
    const body = shInputMode === 'youtube' ? { url } : { text };
    await shStartFromPayload(body, shInputMode, videoFile);
  } catch (e) { alert(e.message); renderShadowSetup(); }
}

async function shFetchTranscriptJson(endpoint, body, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs || 12000);
  try {
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body),
      signal: controller.signal,
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    return { ok: res.ok, status: res.status, data };
  } finally {
    clearTimeout(timer);
  }
}

async function shStartFromPayload(body, mode, videoFile) {
  let result = null;
  if (mode === 'youtube' && body.url) {
    try {
      result = await shFetchTranscriptJson(SH_LOCAL_BRIDGE, body, 20000);
    } catch (e) {
      result = null;
    }
  }
  if (!result || !result.ok) {
    result = await shFetchTranscriptJson(API + '/api/shadow/transcript', body, 30000);
  }
  const data = result.data || {};
  if (!result.ok) {
    if (mode === 'youtube' && data.fallback === 'paste_transcript') {
      shRenderYoutubeTranscriptFallback(body.url, data.error);
      return;
    }
    alert(data.error || 'Could not load transcript.');
    renderShadowSetup();
    return;
  }
  shSegments = data.segments;
  shDuration = data.duration;
  shVideoId = mode === 'youtube' ? data.video_id : null;
  shClearLocalVideo();
  if (mode === 'upload' && videoFile) {
    shLocalVideoUrl = URL.createObjectURL(videoFile);
    shLocalVideoName = videoFile.name || 'Uploaded video';
    shLocalMediaKind = (videoFile.type || '').startsWith('audio/') || /\.(m4a|mp3|aac|wav|ogg)$/i.test(videoFile.name || '') ? 'audio' : 'video';
  }
  shVideoTitle = shLocalVideoName || data.title || 'Untitled';
  shVideoChannel = mode === 'upload' ? (shLocalMediaKind === 'audio' ? 'Local audio' : 'Local video') : (data.channel || '');
  shRevealed = 0; shCaught = {}; shBlocks = []; shKw = '';
  shNotebook = []; shPopup = null; shTranslations = {};
  shDomainPreset = 'auto'; shDomainCustom = ''; shDomainResult = null;
  shDomainLoading = false; shDomainError = '';
  shPlaying = false; shTime = 0;
  shPhase = 'active';
  renderShadow();
}

// ── YouTube IFrame API ──
function shLoadYTApi() {
  if (window.YT && window.YT.Player) { shCreatePlayer(); return; }
  const tag = document.createElement('script');
  tag.src = 'https://www.youtube.com/iframe_api';
  document.head.appendChild(tag);
  window.onYouTubeIframeAPIReady = shCreatePlayer;
}

function shCreatePlayer() {
  const el = document.getElementById('sh-yt-embed');
  if (!el || !shVideoId) return;
  shPlayer = new YT.Player('sh-yt-embed', {
    videoId: shVideoId,
    width: '100%',
    height: '100%',
    playerVars: { rel: 0, modestbranding: 1, controls: 0, showinfo: 0, iv_load_policy: 3 },
    events: {
      onReady: function() {
        if (shTimePoll) clearInterval(shTimePoll);
        shTimePoll = setInterval(shPollTime, 100);
        // Disable subtitles/captions — must use setOption, not unloadModule
        try {
          shPlayer.setOption('captions', 'track', {});
          shPlayer.setOption('cc', 'track', {});
        } catch(e) {}
        // Also try unloading the module entirely
        try { shPlayer.unloadModule('captions'); } catch(e) {}
        try { shPlayer.unloadModule('cc'); } catch(e) {}
      },
      onStateChange: function(e) {
        shPlaying = e.data === YT.PlayerState.PLAYING;
        // Lightweight update — don't re-render (would destroy iframe)
        shUpdateTimeParts();
        // Update play button icon
        const pbtn = document.querySelector('.sh-play-btn');
        if (pbtn) pbtn.innerHTML = shPlaying
          ? '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>'
          : '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>';
        // Update big video play overlay
        const bvPlay = document.querySelector('.sh-bv-play');
        if (shPlaying && bvPlay) bvPlay.remove();
        else if (!shPlaying && !document.querySelector('.sh-bv-play')) {
          const bv = document.querySelector('.sh-bigvideo');
          if (bv) { const btn = document.createElement('button'); btn.className='sh-bv-play idle'; btn.innerHTML='<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>'; bv.appendChild(btn); }
        }
      }
    },
  });
}

function shLocalVideoElement() {
  return document.getElementById('sh-local-video');
}

function shScaleTranscriptToDuration(duration) {
  if (shLocalVideoScaled || !Number.isFinite(duration) || duration <= 0) return;
  const oldDuration = shDuration || duration;
  if (!oldDuration || oldDuration <= 0) {
    shDuration = duration;
    shLocalVideoScaled = true;
    return;
  }
  const scale = duration / oldDuration;
  for (const seg of shSegments) {
    seg.start *= scale;
    seg.end *= scale;
    for (const w of seg.words) w.start *= scale;
  }
  shDuration = duration;
  shLocalVideoScaled = true;
}

function shLocalVideoReady(video) {
  shScaleTranscriptToDuration(video.duration);
  shUpdateTimeParts();
}

function shUpdateBigPlayOverlay() {
  const bv = document.getElementById('sh-bigvideo') || document.querySelector('.sh-bigvideo');
  if (!bv) return;
  const existing = bv.querySelector('.sh-bv-play');
  if (shPlaying) {
    if (existing) existing.remove();
  } else if (!existing) {
    const btn = document.createElement('button');
    btn.className = 'sh-bv-play idle';
    btn.innerHTML = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>';
    bv.appendChild(btn);
  }
}

function shLocalVideoState(playing) {
  shPlaying = playing;
  const v = shLocalVideoElement();
  if (v) shTime = v.currentTime || 0;
  shUpdateTimeParts();
  shUpdateVideoPane();
  shUpdateBigPlayOverlay();
}

function shPollTime() {
  const localVideo = shLocalVideoElement();
  if (localVideo) {
    shTime = localVideo.currentTime || 0;
  } else if (shPlayer && shPlayer.getCurrentTime) {
    shTime = shPlayer.getCurrentTime();
  } else {
    return;
  }
  // Update UI elements that depend on time without full re-render
  shUpdateTimeParts();
}

function shUpdateTimeParts() {
  const tsEl = document.getElementById('sh-ts-now');
  if (tsEl) tsEl.textContent = shFmt(shTime);
  const fillEl = document.getElementById('sh-track-fill');
  const handleEl = document.getElementById('sh-track-handle');
  if (fillEl) fillEl.style.width = (shTime / shDuration * 100) + '%';
  if (handleEl) handleEl.style.left = (shTime / shDuration * 100) + '%';
  const durEl = document.getElementById('sh-duration-label');
  if (durEl) durEl.textContent = shFmt(shDuration);
  // Update hint
  const hintEl = document.getElementById('sh-pencil-hint');
  if (hintEl) {
    const words = shAllWords();
    const pending = shPendingCount(words);
    if (pending > 0) {
      hintEl.innerHTML = '<kbd>Enter</kbd> reveal <span class="reveal-count">' + pending + ' word' + (pending > 1 ? 's' : '') + '</span> up to ' + shFmt(shTime);
    } else {
      hintEl.innerHTML = '<kbd>Enter</kbd> keep listening — nothing new past <b>' + shFmt(shTime) + '</b> yet';
    }
  }
  // Update live dot
  const dotEl = document.getElementById('sh-live-dot');
  if (dotEl) dotEl.className = 'sh-live-dot' + (shPlaying ? '' : ' paused');
  // Update pencil ts
  const ptsEl = document.getElementById('sh-pencil-ts');
  if (ptsEl) ptsEl.textContent = shFmt(shTime);
  // Update counts
  const cEl = document.getElementById('sh-caught-count');
  const hEl = document.getElementById('sh-hard-count');
  if (cEl) cEl.textContent = Object.keys(shCaught).length;
  if (hEl) {
    const words = shAllWords();
    let hc = 0;
    const seen = new Set();
    for (let i = 0; i < shRevealed; i++) {
      const w = words[i];
      if (w.is_hard && !seen.has(w.norm)) { seen.add(w.norm); hc++; }
    }
    hEl.textContent = hc;
  }
}

function shPendingCount(words) {
  let n = 0;
  for (const w of words) { if (w.start <= shTime + 0.001) n++; else break; }
  return Math.max(0, n - shRevealed);
}

function shTogglePlay() {
  const localVideo = shLocalVideoElement();
  if (localVideo) {
    if (localVideo.paused || localVideo.ended) {
      localVideo.play().catch(() => {});
      shPlaying = true;
    } else {
      localVideo.pause();
      shPlaying = false;
    }
    shUpdateVideoPane();
    shUpdateBigPlayOverlay();
    return;
  }
  if (!shPlayer || !shPlayer.getPlayerState) return;
  // Use YouTube API state instead of our variable (more reliable)
  const state = shPlayer.getPlayerState();
  // YT.PlayerState: 1=playing, 2=paused, 0=ended, -1=unstarted, 3=buffering
  if (state === 1 || state === 3) {
    shPlayer.pauseVideo();
    shPlaying = false;
  } else {
    shPlayer.playVideo();
    shPlaying = true;
  }
  // Update UI without rebuilding DOM
  shUpdateVideoPane();
  const dot = document.getElementById('sh-live-dot');
  if (dot) dot.classList.toggle('paused', !shPlaying);
  const bvPlay = document.querySelector('.sh-bv-play');
  if (shPlaying && bvPlay) bvPlay.remove();
  else if (!shPlaying && !document.querySelector('.sh-bv-play')) {
    const bv = document.getElementById('sh-bigvideo');
    if (bv) { const btn = document.createElement('button'); btn.className='sh-bv-play idle'; btn.innerHTML='<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>'; bv.appendChild(btn); }
  }
}

function shSeek(e) {
  const r = e.currentTarget.getBoundingClientRect();
  const frac = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
  shTime = +(frac * shDuration).toFixed(1);
  const localVideo = shLocalVideoElement();
  if (localVideo) localVideo.currentTime = shTime;
  else if (shPlayer && shPlayer.seekTo) shPlayer.seekTo(shTime, true);

  // Auto-reveal all words up to the new time (so transcript stays in sync)
  const words = shAllWords();
  let target = 0;
  for (const w of words) { if (w.start <= shTime + 0.001) target++; else break; }
  if (target > shRevealed) {
    // Reveal without scoring keywords (user didn't type for this section)
    const block = { from: shRevealed, to: target, translation: '' };
    shBlocks.push(block);
    shRevealed = target;
    shRenderSurface();
  }

  shUpdateTimeParts();
}

// Drag-to-scrub on the progress bar
function shInitScrubDrag() {
  document.addEventListener('mousedown', (e) => {
    const track = e.target.closest('.sh-track, .sh-imm-track');
    if (!track) return;
    e.preventDefault();
    const doSeek = (ev) => {
      const r = track.getBoundingClientRect();
      const frac = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
      shTime = +(frac * shDuration).toFixed(1);
      const localVideo = shLocalVideoElement();
      if (localVideo) localVideo.currentTime = shTime;
      else if (shPlayer && shPlayer.seekTo) shPlayer.seekTo(shTime, true);
      shUpdateTimeParts();
    };
    doSeek(e);
    const onMove = (ev) => { ev.preventDefault(); doSeek(ev); };
    const onUp = () => {
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onUp);
    };
    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);
  });
}
shInitScrubDrag();

// ── Reveal ──
function shReveal() {
  const words = shAllWords();
  // How many words at current playhead
  let target = 0;
  for (const w of words) { if (w.start <= shTime + 0.001) target++; else break; }
  if (target <= shRevealed) {
    const active = document.getElementById('sh-active-line');
    if (active) { active.classList.add('shake'); clearTimeout(shShakeTimer); shShakeTimer = setTimeout(() => active.classList.remove('shake'), 420); }
    return;
  }

  // Pause video on reveal
  const localVideo = shLocalVideoElement();
  if (localVideo && shPlaying) {
    localVideo.pause();
    shPlaying = false;
  } else if (shPlayer && shPlayer.pauseVideo && shPlaying) {
    shPlayer.pauseVideo();
    shPlaying = false;
  }

  // Score keywords against newly revealed words
  const kwSet = new Set(
    shKw.toLowerCase().split(/\s+/).map(k => k.replace(/^\?+/, '').replace(/[^a-z']/g, '')).filter(Boolean)
  );
  for (let i = shRevealed; i < target; i++) {
    const w = words[i];
    if (!w.is_stop && shMatched(w.norm, kwSet)) shCaught[i] = true;
  }

  // Create a reveal block: all words from lastReveal to target = one passage
  const block = { from: shRevealed, to: target, translation: '' };
  shBlocks.push(block);
  shRevealed = target;
  shKw = '';

  // Update surface (no video rebuild)
  shRenderSurface();
  shUpdateVideoPane();

  // Scroll surface to bottom + focus input
  requestAnimationFrame(() => {
    const surface = document.getElementById('sh-surface');
    if (surface) surface.scrollTop = surface.scrollHeight;
    const inp = document.getElementById('sh-draft-input');
    if (inp) inp.focus();
  });
}

// ── Build blocks HTML (one block per Enter press) ──
function shBuildBlocksHtml() {
  const words = shAllWords();
  const html = [];
  for (let bi = 0; bi < shBlocks.length; bi++) {
    const block = shBlocks[bi];
    const startTime = words[block.from] ? words[block.from].start : 0;
    let wordsHtml = '';
    for (let wi = block.from; wi < block.to; wi++) {
      const w = words[wi];
      let cls = 'sh-w';
      if (w.is_stop) cls += ' sh-w-stop';
      else {
        cls += ' clickable';
        if (shCaught[wi]) cls += ' sh-w-caught';
        if (w.is_hard) cls += ' sh-w-hard';
        if (!shCaught[wi] && !w.is_hard && !w.is_stop) cls += ' sh-w-missed';
        if (shNotebook.includes(w.norm)) cls += ' added';
      }
      const onclick = w.is_stop ? '' : ' onclick="shOpenWord(event,' + wi + ')"';
      wordsHtml += '<span class="' + cls + '"' + onclick + '>' + esc(w.raw) + '</span> ';
    }
    let transHtml = '';
    if (block.translation) {
      transHtml = '<div class="sh-seg-trans" id="sh-block-trans-' + bi + '"><span class="tt">\u8BD1</span><span class="tx">' + esc(block.translation) + '</span></div>';
    } else {
      transHtml = '<div class="sh-seg-trans" id="sh-block-trans-' + bi + '"><button class="sh-translate-btn" onclick="event.stopPropagation();shTranslateBlock(' + bi + ',this)">\u8BD1 Translate</button></div>';
    }
    html.push(
      '<div class="sh-seg"><span class="sh-seg-ts">' + shFmt(startTime) + '</span>' +
      '<div class="sh-seg-text">' + wordsHtml + '</div>' + transHtml + '</div>'
    );
  }
  return html;
}

// ── Update only the writing surface (no video re-render) ──
function shRenderSurface() {
  const words = shAllWords();
  const finished = shRevealed >= words.length;
  const pending = shPendingCount(words);
  const blocksHtml = shBuildBlocksHtml();

  const surface = document.getElementById('sh-surface');
  if (!surface) return;

  surface.innerHTML = `
    <div class="sh-doc-head">
      <div class="sh-doc-kicker">Shadow listening</div>
      <div class="sh-doc-title">${esc(shVideoTitle)}</div>
      <div class="sh-doc-meta">Your notes and the transcript share one page — press <b>Enter</b> to print what you've heard so far.</div>
    </div>
    ${shDomainPanelHtml()}
    ${blocksHtml.join('')}
    ${!finished ? `
    <div class="sh-active" id="sh-active-line">
      <span class="sh-active-ts"><span class="sh-live-dot${shPlaying ? '' : ' paused'}" id="sh-live-dot"></span><span id="sh-pencil-ts">${shFmt(shTime)}</span></span>
      <input class="sh-draft" id="sh-draft-input" value="${esc(shKw)}"
             placeholder="${shRevealed === 0 ? 'Press play, then type the words you catch...' : 'keep jotting what you hear...'}"
             onkeydown="if(event.key==='Enter'){event.preventDefault();shReveal()}"
             oninput="shKw=this.value;shResumeOnType()" autocomplete="off">
      <div class="sh-hint" id="sh-pencil-hint">
        <kbd>Enter</kbd>
        ${pending > 0
          ? 'reveal <span class="reveal-count">' + pending + ' word' + (pending > 1 ? 's' : '') + '</span> up to ' + shFmt(shTime)
          : 'keep listening — nothing new past <b>' + shFmt(shTime) + '</b> yet'}
      </div>
    </div>` : `
    <div class="sh-done-cta">
      <button class="sh-primary-btn" onclick="shShowSummary()">Finish session &middot; review words &rarr;</button>
    </div>`}`;
}

// Resume playback when user starts typing (after a reveal paused it)
function shResumeOnType() {
  const localVideo = shLocalVideoElement();
  if (!shPlaying && localVideo) {
    localVideo.play().catch(() => {});
    shPlaying = true;
    shUpdateVideoPane();
    shUpdateBigPlayOverlay();
    const dot = document.getElementById('sh-live-dot');
    if (dot) dot.classList.remove('paused');
  } else if (!shPlaying && shPlayer && shPlayer.playVideo) {
    shPlayer.playVideo();
    shPlaying = true;
    shUpdateVideoPane();
    const dot = document.getElementById('sh-live-dot');
    if (dot) dot.classList.remove('paused');
  }
}

// ── Update video pane stats (no DOM rebuild) ──
function shUpdateVideoPane() {
  const playIcon = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>';
  const pauseIcon = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>';
  const btn = document.querySelector('.sh-play-btn');
  if (btn) btn.innerHTML = shPlaying ? pauseIcon : playIcon;
  const cc = document.getElementById('sh-caught-count');
  if (cc) cc.textContent = Object.keys(shCaught).length;
}

// ── Active render (full, called once on initial load) ──
function renderShadowActive() {
  const words = shAllWords();
  const finished = shRevealed >= words.length;
  const pending = shPendingCount(words);
  const blocksHtml = shBuildBlocksHtml();
  const revPct = shRevealed > 0 ? (words[Math.min(shRevealed, words.length) - 1].start / shDuration * 100) : 0;

  const playIcon = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>';
  const pauseIcon = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>';
  const expandIcon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3m13-5v3a2 2 0 0 1-2 2h-3"/></svg>';

  document.getElementById('app').innerHTML = `
    <div class="sh-page" onclick="shDismissPopup()">
      <!-- left video pane -->
      <div class="sh-videopane" id="sh-videopane">
        <div class="sh-bigvideo" id="sh-bigvideo" onclick="shTogglePlay()">
          ${shVideoId ? '<div id="sh-yt-embed"></div>' : ''}
          ${shLocalVideoUrl && shLocalMediaKind === 'video' ? '<video id="sh-local-video" class="sh-local-video" src="' + esc(shLocalVideoUrl) + '" playsinline onloadedmetadata="shLocalVideoReady(this)" onplay="shLocalVideoState(true)" onpause="shLocalVideoState(false)" onended="shLocalVideoState(false)"></video>' : ''}
          ${shLocalVideoUrl && shLocalMediaKind === 'audio' ? '<div class="sh-audio-visual"><div><div class="name">' + esc(shLocalVideoName || 'Local audio') + '</div><div class="kind">audio shadowing</div></div></div><audio id="sh-local-video" class="sh-local-audio" src="' + esc(shLocalVideoUrl) + '" controls onloadedmetadata="shLocalVideoReady(this)" onplay="shLocalVideoState(true)" onpause="shLocalVideoState(false)" onended="shLocalVideoState(false)" onclick="event.stopPropagation()"></audio>' : ''}
          ${!shVideoId && !shLocalVideoUrl ? '<span class="sh-bv-tag">AUDIO ONLY</span>' : ''}
          ${shLocalVideoUrl ? '<span class="sh-bv-tag">' + (shLocalMediaKind === 'audio' ? 'LOCAL AUDIO' : 'LOCAL VIDEO') + '</span>' : ''}
          ${!shPlaying ? '<button class="sh-bv-play idle">' + playIcon + '</button>' : ''}
          <button class="sh-imm-toggle" onclick="event.stopPropagation();shEnterImmersive()">${expandIcon} Immersive</button>
        </div>
        <div class="sh-vmeta">
          <div>
            <div class="sh-vtitle">${esc(shVideoTitle)}</div>
            <div class="sh-vchannel">${esc(shVideoChannel)}</div>
          </div>
          <div class="sh-vcounts"><b id="sh-caught-count">${Object.keys(shCaught).length}</b> caught<br><span class="hd" id="sh-hard-count">0</span> to learn</div>
        </div>
        <div class="sh-scrub">
          <button class="sh-play-btn" onclick="event.stopPropagation();shTogglePlay()">${shPlaying ? pauseIcon : playIcon}</button>
          <span class="sh-scrub-time" id="sh-ts-now">${shFmt(shTime)}</span>
          <div class="sh-track" onclick="event.stopPropagation();shSeek(event)">
            <div class="sh-track-rev" style="width:${revPct}%"></div>
            <div class="sh-track-fill" id="sh-track-fill" style="width:${(shTime / shDuration * 100)}%"></div>
            <div class="sh-track-handle" id="sh-track-handle" style="left:${(shTime / shDuration * 100)}%"></div>
          </div>
          <span class="sh-scrub-time" id="sh-duration-label">${shFmt(shDuration)}</span>
        </div>
        <div class="sh-legend">
          <span class="sh-lg"><span class="sw caught"></span> caught</span>
          <span class="sh-lg"><span class="sw missed"></span> missed</span>
          <span class="sh-lg"><span class="sw hard"></span> worth learning</span>
          <span class="sh-lg"><span class="sw stop"></span> filler</span>
        </div>
        <div class="sh-pane-foot">
          <div class="sh-pane-hint">Type what you hear on the right,<br>then press <b>Enter</b> to reveal up to <span id="sh-pane-hint-ts">${shFmt(shTime)}</span>.</div>
          <button class="sh-ghost-btn" onclick="event.stopPropagation();shShowSummary()">End session</button>
        </div>
        <button class="sh-imm-exit-btn" onclick="event.stopPropagation();shExitImmersive()">Exit · Esc</button>
        <div class="sh-imm-jot">
          <span class="sh-live-dot${shPlaying ? '' : ' paused'}"></span>
          <input id="sh-imm-input"
                 placeholder="type the words you catch..."
                 onkeydown="shImmKeydown(event)"
                 oninput="shKw=this.value;shSyncImmInput();shResumeOnType()" autocomplete="off">
          <span class="sh-imm-ek"><kbd>Enter</kbd> reveal</span>
        </div>
      </div>
      <!-- writing surface -->
      <div class="sh-surface" id="sh-surface">
        <div class="sh-doc-head">
          <div class="sh-doc-kicker">Shadow listening</div>
          <div class="sh-doc-title">${esc(shVideoTitle)}</div>
          <div class="sh-doc-meta">Your notes and the transcript share one page — press <b>Enter</b> to print what you've heard so far.</div>
        </div>
        ${shDomainPanelHtml()}
        ${blocksHtml.join('')}
        ${!finished ? `
        <div class="sh-active" id="sh-active-line">
          <span class="sh-active-ts"><span class="sh-live-dot${shPlaying ? '' : ' paused'}" id="sh-live-dot"></span><span id="sh-pencil-ts">${shFmt(shTime)}</span></span>
          <input class="sh-draft" id="sh-draft-input" value="${esc(shKw)}"
                 placeholder="${shRevealed === 0 ? 'Press play, then type the words you catch...' : 'keep jotting what you hear...'}"
                 onkeydown="if(event.key==='Enter'){event.preventDefault();shReveal()}"
                 oninput="shKw=this.value;shResumeOnType()" autocomplete="off">
          <div class="sh-hint" id="sh-pencil-hint">
            <kbd>Enter</kbd>
            ${pending > 0
              ? 'reveal <span class="reveal-count">' + pending + ' word' + (pending > 1 ? 's' : '') + '</span> up to ' + shFmt(shTime)
              : 'keep listening — nothing new past <b>' + shFmt(shTime) + '</b> yet'}
          </div>
        </div>` : `
        <div class="sh-done-cta">
          <button class="sh-primary-btn" onclick="shShowSummary()">Finish session &middot; review words &rarr;</button>
        </div>`}
      </div>
    </div>`;

  // Init YouTube player (first render only)
  if (shVideoId && !shPlayer) shLoadYTApi();
  if (shLocalVideoUrl) {
    if (shTimePoll) clearInterval(shTimePoll);
    shTimePoll = setInterval(shPollTime, 100);
  }

  const inp = document.getElementById('sh-draft-input');
  if (inp) inp.focus();
  requestAnimationFrame(() => {
    const surface = document.getElementById('sh-surface');
    if (surface) surface.scrollTop = surface.scrollHeight;
  });
}

// ── Immersive / fullscreen mode ──
let shImmersive = false;

function shEnterImmersive() {
  shImmersive = true;
  // Just add a CSS class to make the page go fullscreen — same player, same state
  const page = document.querySelector('.sh-page');
  if (page) page.classList.add('sh-page-immersive');
  // Request browser fullscreen on the page element
  if (page) {
    (page.requestFullscreen || page.webkitRequestFullscreen || (() => {})).call(page);
  }
  // Listen for fullscreen exit
  shImmFsHandler = () => {
    if (!document.fullscreenElement && !document.webkitFullscreenElement) {
      shExitImmersive();
    }
  };
  document.addEventListener('fullscreenchange', shImmFsHandler);
  document.addEventListener('webkitfullscreenchange', shImmFsHandler);
  // Focus the draft input
  const inp = document.getElementById('sh-draft-input');
  if (inp) inp.focus();
}
let shImmFsHandler = null;

async function shTranslateBlock(blockIdx, btn) {
  const block = shBlocks[blockIdx];
  if (!block || block.translation) return;
  if (btn) { btn.disabled = true; btn.textContent = 'translating...'; }
  const words = shAllWords();
  const blockText = words.slice(block.from, block.to).map(w => w.raw).join(' ');
  try {
    const res = await fetch(API + '/api/shadow/reveal', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ chunk: blockText, keywords: [] }),
    });
    const data = await res.json();
    block.translation = data.translation || '(no translation available)';
  } catch {
    block.translation = '(translation failed)';
  }
  const transEl = document.getElementById('sh-block-trans-' + blockIdx);
  if (transEl) {
    transEl.innerHTML = '<span class="tt">\u8BD1</span><span class="tx">' + esc(block.translation) + '</span>';
  }
}

function shImmKeydown(e) {
  if (e.key === 'Enter') { e.preventDefault(); shReveal(); }
  else if (e.key === 'Escape') { e.preventDefault(); shExitImmersive(); }
}

// Sync immersive input → main input
function shSyncImmInput() {
  const immInp = document.getElementById('sh-imm-input');
  const mainInp = document.getElementById('sh-draft-input');
  if (immInp && mainInp) mainInp.value = immInp.value;
}

function shExitImmersive() {
  if (!shImmersive) return;
  shImmersive = false;
  // Remove immersive class
  const page = document.querySelector('.sh-page');
  if (page) page.classList.remove('sh-page-immersive');
  // Clean up fullscreen listener
  if (shImmFsHandler) {
    document.removeEventListener('fullscreenchange', shImmFsHandler);
    document.removeEventListener('webkitfullscreenchange', shImmFsHandler);
    shImmFsHandler = null;
  }
  // Exit browser fullscreen if still active
  if (document.fullscreenElement || document.webkitFullscreenElement) {
    (document.exitFullscreen || document.webkitExitFullscreen || (() => {})).call(document);
  }
  const inp = document.getElementById('sh-draft-input');
  if (inp) inp.focus();
}

// ── Word popup ──
async function shOpenWord(event, wi) {
  event.stopPropagation();
  const words = shAllWords();
  const w = words[wi];
  if (!w || w.is_stop) return;

  const x = event.clientX;
  const y = event.clientY;

  // Show popup immediately with loading state
  shPopup = { norm: w.norm, raw: w.raw.replace(/[^A-Za-z'-]/g, ''), x, y, wi, loading: true };
  shRenderPopup();

  try {
    const res = await fetch(API + '/api/dictionary', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ words: [w.norm] }),
    });
    const data = await res.json();
    if (data.length > 0 && (data[0].def_zh || data[0].def_en)) {
      const d = data[0];
      shPopup = { norm: w.norm, raw: w.raw.replace(/[^A-Za-z'-]/g, ''), x, y, wi, loading: false,
        phonetic: d.phonetic || '', zh: d.def_zh || '', en: d.def_en || '', isHard: w.is_hard, added: d.added };
    } else {
      shPopup = { norm: w.norm, raw: w.raw.replace(/[^A-Za-z'-]/g, ''), x, y, wi, loading: false,
        phonetic: '', zh: '', en: 'No definition found', isHard: w.is_hard, added: false };
    }
    shRenderPopup();
  } catch {
    shPopup = null;
    shRenderPopup();
  }
}

function shRenderPopup() {
  // Remove existing
  let scrim = document.getElementById('sh-popup-scrim');
  let pop = document.getElementById('sh-popup');
  if (scrim) scrim.remove();
  if (pop) pop.remove();

  if (!shPopup) return;

  scrim = document.createElement('div');
  scrim.id = 'sh-popup-scrim';
  scrim.className = 'sh-scrim';
  scrim.onclick = function() { shPopup = null; shRenderPopup(); };
  document.body.appendChild(scrim);

  pop = document.createElement('div');
  pop.id = 'sh-popup';
  pop.className = 'sh-wordpop';
  pop.onclick = function(e) { e.stopPropagation(); };

  const px = Math.min(Math.max(8, shPopup.x - 130), window.innerWidth - 272);
  const py = shPopup.y > window.innerHeight - 230 ? shPopup.y - 210 : shPopup.y + 18;
  pop.style.left = px + 'px';
  pop.style.top = py + 'px';

  if (shPopup.loading) {
    pop.innerHTML = '<div style="color:var(--sub);font-size:12px">loading...</div>';
  } else {
    const phonHtml = shPopup.phonetic ? '<span class="sh-wp-phon">/' + esc(shPopup.phonetic) + '/</span>' : '';
    const zhHtml = shPopup.zh ? '<div class="sh-wp-zh">' + esc(shPopup.zh.split('\n').slice(0,3).join('\n')) + '</div>' : '';
    const enHtml = shPopup.en ? '<div class="sh-wp-en">' + esc(shPopup.en.split('\n').slice(0,2).join('\n')) + '</div>' : '';
    const tagHtml = shPopup.isHard ? '<span class="sh-wp-tag">WORTH LEARNING</span>' : '';
    const inNb = shNotebook.includes(shPopup.norm);
    const addCls = inNb ? 'sh-wp-add added' : 'sh-wp-add';
    const addTxt = inNb ? '\u2713 In your notebook' : '+ Add to Notebook';
    pop.innerHTML =
      '<div><span class="sh-wp-word">' + esc(shPopup.raw) + '</span>' + phonHtml + '</div>' +
      zhHtml + enHtml + tagHtml +
      '<button class="' + addCls + '" id="sh-popup-add-btn" onclick="shAddWordFromPopup()">' + addTxt + '</button>';
  }
  document.body.appendChild(pop);
}

function shDismissPopup() {
  if (shPopup) { shPopup = null; shRenderPopup(); }
}

// ── Add word to notebook ──
async function shAddWordFromPopup() {
  if (!shPopup || shNotebook.includes(shPopup.norm)) return;
  const norm = shPopup.norm;
  const btn = document.getElementById('sh-popup-add-btn');
  if (btn) { btn.textContent = '...'; btn.disabled = true; }
  try {
    await fetch(API + '/api/shadow/save-word', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ word: norm }),
    });
    shNotebook.push(norm);
    if (btn) { btn.textContent = '\u2713 In your notebook'; btn.classList.add('added'); }
    // Update word spans with .added
    document.querySelectorAll('.sh-w.clickable').forEach(el => {
      // Check if this word's norm matches
      const txt = el.textContent.toLowerCase().replace(/[^a-z']/g, '');
      if (txt === norm) el.classList.add('added');
    });
    shShowToast('"' + norm + '" \u5DF2\u52A0\u5165\u751F\u8BCD\u672C');
  } catch {
    if (btn) { btn.textContent = 'Error'; }
  }
}

async function shAddWordFromSummary(btn, norm) {
  if (shNotebook.includes(norm)) return;
  btn.textContent = '...'; btn.disabled = true;
  try {
    await fetch(API + '/api/shadow/save-word', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ word: norm }),
    });
    shNotebook.push(norm);
    btn.textContent = '\u2713 saved'; btn.classList.add('added');
    shShowToast('"' + norm + '" \u5DF2\u52A0\u5165\u751F\u8BCD\u672C');
  } catch { btn.textContent = 'Error'; }
}

function shShowToast(msg) {
  let t = document.getElementById('sh-toast');
  if (t) t.remove();
  t = document.createElement('div');
  t.id = 'sh-toast';
  t.className = 'sh-toast';
  t.textContent = msg;
  document.body.appendChild(t);
  clearTimeout(shToastTimer);
  shToastTimer = setTimeout(() => { if (t.parentNode) t.remove(); }, 1900);
}

// ── Summary modal ──
let shSummaryOpen = false;
function shShowSummary() {
  shSummaryOpen = true;
  shRenderSummary();
}
function shHideSummary() {
  shSummaryOpen = false;
  const el = document.getElementById('sh-summary-scrim');
  if (el) el.remove();
}

function shRenderSummary() {
  if (!shSummaryOpen) return;
  // Remove existing
  let el = document.getElementById('sh-summary-scrim');
  if (el) el.remove();

  const words = shAllWords();
  const caughtCount = Object.keys(shCaught).length;
  let contentRevealed = 0;
  for (let i = 0; i < shRevealed; i++) if (!words[i].is_stop) contentRevealed++;
  // Build learn list
  const seen = new Set();
  const learnList = [];
  for (let i = 0; i < shRevealed; i++) {
    const w = words[i];
    if (w.is_stop || seen.has(w.norm)) continue;
    if (w.is_hard || !shCaught[i]) { seen.add(w.norm); learnList.push({ norm: w.norm, hard: w.is_hard }); }
  }
  learnList.sort((a, b) => (b.hard ? 1 : 0) - (a.hard ? 1 : 0));
  const hardSeen = learnList.filter(l => l.hard).length;
  const contentMissed = Math.max(0, contentRevealed - caughtCount);

  let rowsHtml = '';
  if (learnList.length === 0) {
    rowsHtml = '<div style="font-size:13px;color:var(--sub)">Reveal some transcript first to collect words.</div>';
  } else {
    for (const l of learnList) {
      const inNb = shNotebook.includes(l.norm);
      rowsHtml += '<div class="sh-learn-row"><div><span class="lw">' + esc(l.norm) + '</span></div>' +
        '<button class="ladd' + (inNb ? ' added' : '') + '" onclick="event.stopPropagation();shAddWordFromSummary(this,\'' + esc(l.norm).replace(/'/g, "\\'") + '\')">' +
        (inNb ? '\u2713 saved' : '+ add') + '</button></div>';
    }
  }

  const scrim = document.createElement('div');
  scrim.id = 'sh-summary-scrim';
  scrim.className = 'sh-summary-scrim';
  scrim.onclick = function(e) { if (e.target === scrim) shHideSummary(); };
  scrim.innerHTML = `
    <div class="sh-summary" onclick="event.stopPropagation()">
      <div class="sh-sm-kicker">Session summary</div>
      <div class="sh-sm-title">${esc(shVideoTitle)}</div>
      <div class="sh-sm-stats">
        <div class="sh-stat"><div class="n green">${caughtCount}</div><div class="l">words caught</div></div>
        <div class="sh-stat"><div class="n acc">${hardSeen}</div><div class="l">worth learning</div></div>
        <div class="sh-stat"><div class="n org">${contentMissed}</div><div class="l">content missed</div></div>
      </div>
      <div class="sh-sm-sec-title">Words to learn <span class="c">&middot; tap to save</span></div>
      <div class="sh-learn">${rowsHtml}</div>
      <div class="sh-sm-foot">
        <button class="sh-primary-btn" onclick="shHideSummary()">Keep listening</button>
        <button class="sh-ghost-btn" onclick="shRestart()">Restart</button>
      </div>
    </div>`;
  document.body.appendChild(scrim);
}

function shRestart() {
  shHideSummary();
  shSegments = []; shDuration = 0; shRevealed = 0; shCaught = {}; shBlocks = [];
  shBatch = { from: 0, to: 0 }; shKw = ''; shPlaying = false; shTime = 0;
  shNotebook = []; shPopup = null; shTranslations = {};
  shDomainPreset = 'auto'; shDomainCustom = ''; shDomainResult = null;
  shDomainLoading = false; shDomainError = '';
  if (shTimePoll) { clearInterval(shTimePoll); shTimePoll = null; }
  if (shPlayer && shPlayer.destroy) { try { shPlayer.destroy(); } catch {} }
  shPlayer = null;
  shClearLocalVideo();
  shPhase = 'setup'; shManualPaste = false; shInputMode = 'youtube'; shVideoId = null;
  shVideoTitle = ''; shVideoChannel = '';
  loadShadow();
}

function shNewSession() { shRestart(); }

// ── Utils ────────────────────────────────
function esc(s){const d=document.createElement('div');d.textContent=s==null?'':String(s);return d.innerHTML;}
function speak(word){if(!('speechSynthesis' in window))return;window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(word);u.lang='en-US';u.rate=0.95;window.speechSynthesis.speak(u);}

// ── Init ────────────────────────────────
checkAuth();
</script>
</body>
</html>
"""
