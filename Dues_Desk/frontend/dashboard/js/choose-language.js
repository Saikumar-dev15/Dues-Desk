// The picker shown after sign-up: one or two languages for the dashboard. Saves through /api/auth/languages.
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };
  // the names are shown in their own script, so each one is readable even before its font has loaded
  const LANGS = [
    { code: 'en', name: 'English', english: 'English' },
    { code: 'hi', name: 'हिन्दी', english: 'Hindi' },
    { code: 'te', name: 'తెలుగు', english: 'Telugu' },
    { code: 'ta', name: 'தமிழ்', english: 'Tamil' },
    { code: 'kn', name: 'ಕನ್ನಡ', english: 'Kannada' },
  ];
  I18N.lang = store.get('dd_lang') || 'en';
  let picks = [];

  function apply() {
    document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = I18N.t(el.dataset.i18n); });
    render();
  }

  function render() {
    const grid = $('#grid');
    grid.innerHTML = '';
    for (const l of LANGS) {
      const i = picks.indexOf(l.code);
      const on = i >= 0;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'pk-opt' + (on ? ' on' : '');
      b.lang = l.code;
      b.disabled = !on && picks.length >= 2;
      b.setAttribute('aria-pressed', String(on));
      const name = document.createElement('span'); name.className = 'pk-name'; name.textContent = l.name;
      const en = document.createElement('span'); en.className = 'pk-en'; en.textContent = l.english;
      const badge = document.createElement('span'); badge.className = 'pk-badge';
      badge.textContent = on ? I18N.t(i === 0 ? 'pk_main' : 'pk_second') : '';
      b.append(name, en, badge);
      b.onclick = () => toggle(l.code);
      grid.appendChild(b);
    }
    const n = picks.length;
    $('#count').textContent = n === 0 ? I18N.t('pk_none') : I18N.t(n === 2 ? 'pk_two' : 'pk_one');
    $('#go').disabled = n === 0;
  }

  function toggle(code) {
    $('#err').textContent = '';
    const i = picks.indexOf(code);
    if (i >= 0) picks.splice(i, 1);
    else if (picks.length < 2) picks.push(code);
    render();
  }

  async function save() {
    $('#err').textContent = '';
    $('#go').disabled = true;
    try {
      const r = await fetch('/api/auth/languages', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ languages: picks }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok || !j.user) throw new Error('save');
      store.set('dd_langs', JSON.stringify(j.user.languages));   // the dashboard offers only these
      store.set('dd_lang', j.user.language);                      // and opens in the main one
      location.replace('/');
    } catch {
      $('#err').textContent = I18N.t('pk_e_save');
      $('#go').disabled = picks.length === 0;
    }
  }

  async function start() {
    let j = {};
    try { j = await (await fetch('/api/auth/me')).json(); } catch { /* server unreachable: the page says so below */ }
    if (!j.user) return location.replace('/login');
    picks = [...(j.user.languages || [])].slice(0, 2);
    if (picks.length) $('#back').hidden = false;   // already picked: this page can change the choice
    apply();
  }

  $('#go').onclick = save;
  start();
})();
