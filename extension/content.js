(() => {
  // ── Config ──────────────────────────────
  // Change this to your deployed VocabLens URL
  const API_BASE = 'https://vocablens.onrender.com';

  let popup = null;
  let hideTimer = null;

  // ── Listen for text selection ────────���──
  document.addEventListener('mouseup', async (e) => {
    // Ignore clicks inside our own popup
    if (popup && popup.contains(e.target)) return;

    const sel = window.getSelection().toString().trim();

    // Only trigger for single English words (2-30 chars)
    if (!sel || sel.length < 2 || sel.length > 30 || !/^[a-zA-Z]+(?:['-][a-zA-Z]+)?$/.test(sel)) {
      removePopup();
      return;
    }

    const word = sel.toLowerCase();
    showPopup(e.pageX, e.pageY, word);
  });

  // Click elsewhere to dismiss
  document.addEventListener('mousedown', (e) => {
    if (popup && !popup.contains(e.target)) {
      removePopup();
    }
  });

  // ── Show popup with definition ──────────
  async function showPopup(x, y, word) {
    removePopup();

    popup = document.createElement('div');
    popup.className = 'vocablens-popup';
    popup.innerHTML = `<div class="vl-word">${esc(word)}</div><div style="color:#9B9590;font-size:12px">Loading...</div>`;

    // Position near cursor
    popup.style.left = Math.min(x + 10, window.innerWidth + window.scrollX - 360) + 'px';
    popup.style.top = (y + 20) + 'px';
    document.body.appendChild(popup);

    try {
      const res = await fetch(`${API_BASE}/api/dictionary`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ words: [word] }),
      });

      if (res.status === 401) {
        popup.innerHTML = `
          <button class="vl-close" onclick="this.parentElement.remove()">&times;</button>
          <div class="vl-word">${esc(word)}</div>
          <div class="vl-login-hint">
            <a href="${API_BASE}" target="_blank">Log in to VocabLens</a> to use this extension.
          </div>`;
        return;
      }

      const data = await res.json();
      if (!data.length || (!data[0].def_zh && !data[0].def_en)) {
        popup.innerHTML = `
          <button class="vl-close" onclick="this.parentElement.remove()">&times;</button>
          <div class="vl-word">${esc(word)}</div>
          <div class="vl-error">No definition found.</div>`;
        return;
      }

      const r = data[0];
      const phonHtml = r.phonetic ? `<div class="vl-phonetic">/${esc(r.phonetic)}/</div>` : '';
      const zhHtml = r.def_zh ? `<div class="vl-def-zh">${esc(r.def_zh.split('\n').slice(0, 3).join('\n'))}</div>` : '';
      const enHtml = r.def_en ? `<div class="vl-def-en">${esc(r.def_en.split('\n').slice(0, 2).join('\n'))}</div>` : '';
      const addBtn = r.added
        ? `<button class="vl-btn vl-added" disabled>In Notebook</button>`
        : `<button class="vl-btn" id="vl-add-btn">+ Save</button>`;

      popup.innerHTML = `
        <button class="vl-close" onclick="this.parentElement.remove()">&times;</button>
        <div class="vl-word">${esc(r.word)} <button class="vl-speak" onclick="vlSpeak('${esc(r.word)}')">&#128266;</button></div>
        ${phonHtml}${zhHtml}${enHtml}
        <div class="vl-actions">${addBtn}</div>`;

      // Wire save button
      const addBtnEl = popup.querySelector('#vl-add-btn');
      if (addBtnEl) {
        addBtnEl.addEventListener('click', async () => {
          addBtnEl.disabled = true;
          addBtnEl.textContent = '...';
          try {
            await fetch(`${API_BASE}/api/import`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              credentials: 'include',
              body: JSON.stringify({ words: [word] }),
            });
            addBtnEl.textContent = 'Saved';
            addBtnEl.classList.add('vl-added');
          } catch {
            addBtnEl.textContent = 'Error';
          }
        });
      }
    } catch (err) {
      popup.innerHTML = `
        <button class="vl-close" onclick="this.parentElement.remove()">&times;</button>
        <div class="vl-word">${esc(word)}</div>
        <div class="vl-error">Could not connect to VocabLens.</div>`;
    }
  }

  function removePopup() {
    if (popup) {
      popup.remove();
      popup = null;
    }
  }

  function esc(s) {
    const d = document.createElement('div');
    d.textContent = s || '';
    return d.innerHTML;
  }

  // Expose speak function globally for onclick
  window.vlSpeak = function(word) {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(word);
    u.lang = 'en-US';
    u.rate = 0.95;
    window.speechSynthesis.speak(u);
  };
})();
