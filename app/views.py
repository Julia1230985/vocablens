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


  /* Shadow listening */
  .shadow-page { max-width: 1120px; margin: 0 auto; padding: 4px 0 56px; }
  .shadow-head { display: flex; justify-content: space-between; gap: 18px; align-items: flex-end; margin-bottom: 18px; }
  .shadow-title { font-size: 24px; font-weight: 760; letter-spacing: -.2px; color: var(--text); }
  .shadow-sub { font-size: 13px; color: var(--sub); margin-top: 4px; max-width: 620px; }
  .shadow-status { font-size: 12px; color: var(--accent); background: var(--accent-bg); border: 1px solid rgba(139,126,116,.16); border-radius: 999px; padding: 6px 11px; white-space: nowrap; }
  .shadow-grid { display: grid; grid-template-columns: 360px minmax(0, 1fr); gap: 18px; align-items: start; }
  .shadow-panel { background: var(--card); border: 1px solid var(--border-light); border-radius: var(--radius); box-shadow: var(--shadow-sm); padding: 18px; }
  .shadow-panel h3 { font-size: 14px; color: var(--accent); margin-bottom: 10px; }
  .shadow-input, .shadow-textarea { width: 100%; border: 1.5px solid var(--border); border-radius: var(--radius-sm); background: var(--bg); color: var(--text); font-size: 14px; padding: 11px 12px; outline: none; }
  .shadow-input:focus, .shadow-textarea:focus { border-color: var(--accent-light); box-shadow: 0 0 0 3px rgba(139,126,116,.06); }
  .shadow-textarea { min-height: 260px; resize: vertical; line-height: 1.65; }
  .shadow-actions { display: flex; gap: 9px; flex-wrap: wrap; margin-top: 12px; }
  .shadow-btn { border: none; border-radius: var(--radius-sm); padding: 9px 13px; font-size: 13px; font-weight: 650; cursor: pointer; background: var(--accent); color: #fff; }
  .shadow-btn.secondary { background: var(--green); }
  .shadow-btn.ghost { background: var(--bg-warm); color: var(--text); border: 1px solid var(--border); }
  .shadow-meter { margin-top: 14px; height: 8px; border-radius: 999px; background: var(--bg-warm); overflow: hidden; }
  .shadow-meter span { display: block; height: 100%; background: var(--green); width: 0%; transition: width .2s; }
  .shadow-doc { min-height: 460px; }
  .shadow-empty { color: var(--sub); font-size: 14px; line-height: 1.7; padding: 28px; text-align: center; }
  .shadow-sentence { border-bottom: 1px solid var(--border-light); padding: 16px 0; }
  .shadow-sentence:first-child { padding-top: 0; }
  .shadow-sent-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 8px; }
  .shadow-sent-no { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .6px; }
  .shadow-sent-tools { display: flex; gap: 7px; flex-wrap: wrap; }
  .shadow-tool { border: 1px solid var(--border); background: var(--card); color: var(--accent); border-radius: 999px; padding: 4px 9px; font-size: 11px; font-weight: 650; cursor: pointer; }
  .shadow-words { font-size: 18px; line-height: 1.9; }
  .shadow-word { display: inline; border-radius: 6px; padding: 1px 3px; margin: 0 1px; cursor: pointer; transition: background .15s, color .15s; }
  .shadow-word:hover { background: var(--accent-bg); color: var(--accent); }
  .shadow-word.stop { color: var(--sub); cursor: default; }
  .shadow-word.saved { background: var(--green-bg); color: var(--green); }
  .shadow-note { margin-top: 12px; color: var(--sub); font-size: 12px; min-height: 18px; }
  .shadow-kbd { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; background: var(--bg-warm); border: 1px solid var(--border); border-radius: 5px; padding: 1px 5px; color: var(--accent); }
  @media (max-width: 820px) { .shadow-grid { grid-template-columns: 1fr; } .shadow-head { display: block; } .shadow-status { display: inline-block; margin-top: 10px; } }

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


// ── Shadow Listening ───────────────────
let shadowTitle = '';
let shadowSentences = [];
let shadowReveal = 0;
let shadowSavedWords = new Set();
let shadowSavedSentences = new Set();
let shadowMsg = '';
const SHADOW_STOP = new Set(('a an the of to in on at for and but so or it its that this these those is are was were be been being i you he she we they my your his her our their do does did can could should would will may might not no as by from with about into over out up if then than what when where who which how').split(' '));

function loadShadow() { document.onkeydown = null; renderShadowSetup(); }
function shadowSplit(text) { return (text || '').replace(/\s+/g, ' ').trim().split(/(?<=[.!?])\s+/).map(s => s.trim()).filter(Boolean); }
function shadowNorm(raw) { return (raw || '').toLowerCase().replace(/[^a-z']/g, '').replace(/^'+|'+$/g, ''); }
function renderShadowSetup() {
  document.getElementById('app').innerHTML = `
    <div class="shadow-page">
      <div class="shadow-head">
        <div><div class="shadow-title">Shadow Listening</div><div class="shadow-sub">Paste a transcript, reveal it sentence by sentence, and save useful words or sentences into your cloud notebook.</div></div>
        <div class="shadow-status">cloud notebook</div>
      </div>
      <div class="shadow-grid">
        <div class="shadow-panel">
          <h3>Session</h3>
          <input id="shadow-title" class="shadow-input" placeholder="Title, e.g. Fed speech or AI podcast">
          <div style="height:10px"></div>
          <textarea id="shadow-text" class="shadow-textarea" placeholder="Paste transcript or paragraph here..."></textarea>
          <div class="shadow-actions"><button class="shadow-btn" onclick="shadowStart()">Start</button><button class="shadow-btn ghost" onclick="shadowLoadDemo()">Demo text</button></div>
          <div class="shadow-note">Tip: use <span class="shadow-kbd">Reveal next</span>, then click content words to save them.</div>
        </div>
        <div class="shadow-panel shadow-doc"><div class="shadow-empty">Your revealed transcript will appear here.</div></div>
      </div>
    </div>`;
  setTimeout(() => { const el = document.getElementById('shadow-title'); if (el) el.focus(); }, 50);
}
function shadowLoadDemo() {
  document.getElementById('shadow-title').value = 'AI hardware market note';
  document.getElementById('shadow-text').value = 'The semiconductor industry sits at the center of the AI boom. Companies are racing to secure advanced chips, memory bandwidth, and data center capacity. For investors, the key question is whether demand can keep compounding as hardware supply catches up.';
}
function shadowStart() {
  const text = (document.getElementById('shadow-text') || {}).value || '';
  const sentences = shadowSplit(text);
  if (!sentences.length) return alert('Paste a transcript first.');
  shadowTitle = ((document.getElementById('shadow-title') || {}).value || '').trim() || 'Shadow session';
  shadowSentences = sentences; shadowReveal = 0; shadowSavedWords = new Set(); shadowSavedSentences = new Set(); shadowMsg = '';
  renderShadowActive();
}
function renderShadowActive() {
  const pct = shadowSentences.length ? Math.round((shadowReveal / shadowSentences.length) * 100) : 0;
  let body = !shadowReveal ? '<div class="shadow-empty">Press Reveal next to print the first sentence.</div>' : '';
  for (let i = 0; i < shadowReveal; i++) body += renderShadowSentence(shadowSentences[i], i);
  document.getElementById('app').innerHTML = `
    <div class="shadow-page">
      <div class="shadow-head"><div><div class="shadow-title">${esc(shadowTitle)}</div><div class="shadow-sub">Reveal slowly, catch useful language, and save it to the same notebook used by phone and Hold Option.</div></div><div class="shadow-status">${shadowReveal} / ${shadowSentences.length} revealed</div></div>
      <div class="shadow-grid">
        <div class="shadow-panel"><h3>Controls</h3><div class="shadow-actions"><button class="shadow-btn" onclick="shadowRevealNext()">Reveal next</button><button class="shadow-btn secondary" onclick="shadowRevealAll()">Reveal all</button><button class="shadow-btn ghost" onclick="shadowReset()">New session</button></div><div class="shadow-meter"><span style="width:${pct}%"></span></div><div class="shadow-note" id="shadow-msg">${esc(shadowMsg)}</div></div>
        <div class="shadow-panel shadow-doc">${body}</div>
      </div>
    </div>`;
}
function renderShadowSentence(sentence, idx) {
  const words = sentence.split(/(\s+)/).map(part => {
    if (/^\s+$/.test(part)) return part;
    const norm = shadowNorm(part);
    const stop = !norm || SHADOW_STOP.has(norm) || norm.length < 3;
    const cls = 'shadow-word' + (stop ? ' stop' : '') + (shadowSavedWords.has(norm) ? ' saved' : '');
    const safe = esc(norm).replace(/'/g, "\\'");
    const click = stop ? '' : ` onclick="shadowSaveWord('${safe}')" title="Save ${esc(norm)}"`;
    return `<span class="${cls}"${click}>${esc(part)}</span>`;
  }).join('');
  const saved = shadowSavedSentences.has(idx);
  return `<div class="shadow-sentence"><div class="shadow-sent-head"><div class="shadow-sent-no">sentence ${idx + 1}</div><div class="shadow-sent-tools"><button class="shadow-tool" onclick="shadowSpeak(${idx})">listen</button><button class="shadow-tool" onclick="shadowSaveSentence(${idx})">${saved ? 'saved' : 'save sentence'}</button></div></div><div class="shadow-words">${words}</div></div>`;
}
function shadowRevealNext() { if (shadowReveal < shadowSentences.length) { shadowReveal += 1; shadowMsg = shadowReveal === shadowSentences.length ? 'Session fully revealed.' : ''; renderShadowActive(); } }
function shadowRevealAll() { shadowReveal = shadowSentences.length; shadowMsg = 'Session fully revealed.'; renderShadowActive(); }
function shadowReset() { shadowTitle = ''; shadowSentences = []; shadowReveal = 0; shadowMsg = ''; renderShadowSetup(); }
async function shadowSaveWord(word) {
  const w = shadowNorm(word); if (!w || SHADOW_STOP.has(w)) return;
  shadowSavedWords.add(w); shadowMsg = `Saving "${w}"...`; renderShadowActive();
  try {
    const res = await fetch(API + '/api/import', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ words: [w] }) });
    const data = await res.json(); shadowMsg = data.imported ? `Saved "${w}" to notebook.` : `"${w}" is already in notebook.`;
  } catch (e) { shadowSavedWords.delete(w); shadowMsg = `Could not save "${w}".`; }
  renderShadowActive();
}
async function shadowSaveSentence(idx) {
  const text = shadowSentences[idx]; if (!text) return;
  shadowSavedSentences.add(idx); shadowMsg = 'Saving sentence...'; renderShadowActive();
  try {
    await fetch(API + '/api/sentences', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ text, structure: 'Shadow listening sentence', context: shadowTitle }) });
    shadowMsg = 'Sentence saved to notebook.';
  } catch (e) { shadowSavedSentences.delete(idx); shadowMsg = 'Could not save sentence.'; }
  renderShadowActive();
}
function shadowSpeak(idx) {
  if (!('speechSynthesis' in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(shadowSentences[idx] || '');
  u.lang = 'en-US'; u.rate = 0.92;
  window.speechSynthesis.speak(u);
}

// ── Utils ────────────────────────────────
function esc(s){const d=document.createElement('div');d.textContent=s==null?'':String(s);return d.innerHTML;}
function speak(word){if(!('speechSynthesis' in window))return;window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(word);u.lang='en-US';u.rate=0.95;window.speechSynthesis.speak(u);}

// ── Init ────────────────────────────────
checkAuth();
</script>
</body>
</html>
"""
