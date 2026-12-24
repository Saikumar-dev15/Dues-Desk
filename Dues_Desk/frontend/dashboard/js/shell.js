// Shared by the Calendar, Messages and Invoices pages (and the dashboard):
//   * header + left rail for every page except the dashboard (the dashboard keeps its own markup)
//   * theme and language switch (same storage keys as the dashboard: dd_theme, dd_lang)
//   * small pop-up messages (toasts)
//   * the reminder bell: shows what is due today / overdue, and reminds you on the day
(() => {
  'use strict';
  const { t } = I18N;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // ---- storage + session id (same keys as the dashboard and the voice page) ----
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };
  const sid = store.get('dd_sid') || (() => { const v = crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now(); store.set('dd_sid', v); return v; })();
  I18N.lang = store.get('dd_lang');

  // ---- formatting ----
  const loc = () => I18N.locale;
  const inr = (n) => '₹' + new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(n);
  const inr2 = (n) => '₹' + new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
  const fmt = (iso, o = { day: 'numeric', month: 'short' }) => new Intl.DateTimeFormat(loc(), o).format(new Date(iso + 'T00:00:00'));
  const pad = (n) => String(n).padStart(2, '0');
  const isoOf = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

  // ---- icons ----
  const I = {
    overview: '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/></svg>',
    voice: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
    calendar: '<svg viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>',
    messages: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m4 7 8 6 8-6"/></svg>',
    invoices: '<svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h7"/></svg>',
    dues: '<svg viewBox="0 0 24 24"><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/></svg>',
    buyers: '<svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14a6.5 6.5 0 0 1 3.5 6"/></svg>',
    payments: '<svg viewBox="0 0 24 24"><rect x="2.5" y="5" width="19" height="14" rx="3"/><path d="M2.5 10h19M7 15h3"/></svg>',
    bell: '<svg viewBox="0 0 24 24"><path d="M6 9a6 6 0 0 1 12 0c0 6 2 7.5 2 7.5H4S6 15 6 9zM10 20a2 2 0 0 0 4 0"/></svg>',
    sun: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    moon: '<svg viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/></svg>',
    plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
    check: '<svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
    close: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    contacts: '<svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14a6.5 6.5 0 0 1 3.5 6"/></svg>',
    goals: '<svg viewBox="0 0 24 24"><path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5M3 17.5l9 5 9-5" opacity=".6"/></svg>',
    settings: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
    help: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.2a2.6 2.6 0 0 1 5 .9c0 1.7-2.5 2.1-2.5 3.6M12 17.2v.1"/></svg>',
    logout: '<svg viewBox="0 0 24 24"><path d="M9 4H5.5A1.5 1.5 0 0 0 4 5.5v13A1.5 1.5 0 0 0 5.5 20H9M15 8l4 4-4 4M19 12H9"/></svg>',
    send: '<svg viewBox="0 0 24 24"><path d="M21 3 10.5 13.5M21 3l-6.5 18-4-7.5L3 9.5 21 3z"/></svg>',
    chat: '<svg viewBox="0 0 24 24"><path d="M20 12a8 8 0 0 1-11.7 7.1L4 20l1-3.7A8 8 0 1 1 20 12z"/></svg>',
    star: '<svg viewBox="0 0 24 24"><path d="m12 3.5 2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9L3.5 9.7l5.9-.8L12 3.5z"/></svg>',
    edit: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4"/></svg>',
    search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>',
    lock: '<svg viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="3"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/></svg>',
    palette: '<svg viewBox="0 0 24 24"><path d="M12 3a9 9 0 1 0 0 18c1.2 0 1.8-.8 1.8-1.7 0-.8-.5-1.2-.5-2 0-.9.7-1.5 1.6-1.5H17a4 4 0 0 0 4-4c0-4.4-4-8.8-9-8.8z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10.5" cy="7" r="1"/><circle cx="15.5" cy="7.5" r="1"/></svg>',
    trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>',
    arrow: '<svg viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
    minus: '<svg viewBox="0 0 24 24"><path d="M5 12h14"/></svg>',
    laptop: '<svg viewBox="0 0 24 24"><rect x="5" y="5" width="14" height="10" rx="2"/><path d="M2.5 19h19"/></svg>',
    trip: '<svg viewBox="0 0 24 24"><path d="M21 3 10.5 13.5M21 3l-6.5 18-4-7.5L3 9.5 21 3z"/></svg>',
    shield: '<svg viewBox="0 0 24 24"><path d="M12 3 4.5 6v5.5c0 4.5 3 8 7.5 9.5 4.5-1.5 7.5-5 7.5-9.5V6L12 3z"/><path d="m9 12 2.2 2.2L15.5 10"/></svg>',
    car: '<svg viewBox="0 0 24 24"><path d="M5 16V11l2-5h10l2 5v5M3.5 16h17v3h-3v-1.5h-11V19h-3z"/><circle cx="7.5" cy="13.5" r=".8"/><circle cx="16.5" cy="13.5" r=".8"/></svg>',
    gift: '<svg viewBox="0 0 24 24"><rect x="3.5" y="8.5" width="17" height="4" rx="1"/><path d="M5 12.5V20h14v-7.5M12 8.5V20M12 8.5C10 8.500 7.500 8 7.500 6S10 4 12 8.500zM12 8.5c2 0 4.500-.5 4.500-2.500S14 4 12 8.500z"/></svg>',
    home: '<svg viewBox="0 0 24 24"><path d="M4 11 12 4l8 7v9h-5v-6H9v6H4z"/></svg>',
    phone: '<svg viewBox="0 0 24 24"><rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/></svg>',
    study: '<svg viewBox="0 0 24 24"><path d="M12 5C10 3.500 6.500 3.500 3.500 4.500V18c3-1 6.500-1 8.500.5 2-1.500 5.500-1.500 8.500-.5V4.500C17.500 3.500 14 3.500 12 5zM12 5v13.500"/></svg>',
    other: '<svg viewBox="0 0 24 24"><path d="m12 3.500 2.600 5.400 5.900.8-4.300 4.100 1 5.900L12 16.900l-5.200 2.800 1-5.900-4.300-4.100 5.900-.8L12 3.500z"/></svg>',
    chev: '<svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>',
  };

  // ---- round avatar with initials, colour picked from the name (same buyer = same colour everywhere) ----
  const GRAD = [['#F78250', '#E8532A'], ['#B16CEA', '#7B3FE4'], ['#4E9BFF', '#2E5BFF'], ['#34D399', '#0E9F6E'], ['#F4C542', '#D99A0B'], ['#F472B6', '#DB2777'], ['#38BDF8', '#0284C7']];
  function av(name, cls = '') {
    const w = String(name).trim().split(/\s+/), ini = ((w[0]?.[0] || '') + (w.length > 1 ? w[1][0] : '')).toUpperCase();
    const [a, b] = GRAD[[...String(name)].reduce((h, c) => (h * 31 + c.codePointAt(0)) >>> 0, 7) % GRAD.length];
    return `<span class="av ${cls}" style="--g1:${a};--g2:${b}" aria-hidden="true">${esc(ini)}</span>`;
  }

  // ---- talking to the server ----
  async function api(path, opt = {}) {
    const method = opt.method || 'GET';
    let url = path;
    const init = { method, cache: 'no-store' };
    if (method === 'GET' || method === 'DELETE') url += (path.includes('?') ? '&' : '?') + 'sid=' + encodeURIComponent(sid);
    else if (opt.form) { opt.form.append('sid', sid); init.body = opt.form; }
    else { init.headers = { 'Content-Type': 'application/json' }; init.body = JSON.stringify({ ...(opt.body || {}), sid }); }
    const r = await fetch(url, init);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(j.error || r.status); e.code = j.error; e.status = r.status; throw e; }
    return j;
  }

  // ---- toasts ----
  function toast(text, action) {
    let box = $('#toasts');
    if (!box) { box = document.createElement('div'); box.id = 'toasts'; box.setAttribute('role', 'status'); box.setAttribute('aria-live', 'polite'); document.body.appendChild(box); }
    const el = document.createElement('div');
    el.className = 'toast';
    el.innerHTML = `<span>${esc(text)}</span>${action ? `<button class="toast-act">${esc(action.label)}</button>` : ''}<button class="toast-x" aria-label="${esc(t('toast_close'))}">${I.close}</button>`;
    const kill = () => { el.classList.add('out'); setTimeout(() => el.remove(), 200); };
    $('.toast-x', el).onclick = kill;
    if (action) $('.toast-act', el).onclick = () => { kill(); action.fn(); };
    box.appendChild(el);
    setTimeout(kill, action ? 9000 : 5000);
  }

  // ---- header + rail for the three new pages ----
  const page = document.body.dataset.page;   // 'calendar' | 'messages' | 'invoices' | undefined on the dashboard
  const renderers = [];
  const onRender = (fn) => renderers.push(fn);

  // A dialog in the same style as the other pages: modal(innerHtml) -> { el, close }. Esc and a click outside close it.
  function modal(html) {
    const el = document.createElement('div');
    el.className = 'modal';
    el.innerHTML = html;
    document.body.appendChild(el);
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    const close = () => { el.remove(); document.removeEventListener('keydown', onKey); };
    document.addEventListener('keydown', onKey);
    el.addEventListener('click', (e) => { if (e.target === el) close(); });
    return { el, close };
  }

  // Bottom of the left rail: Help Center and Log out (the dashboard's own markup has the same two buttons)
  function railBottom() {
    return `<div class="rail-bottom"><a href="/help" class="${page === 'help' ? 'on' : ''}" data-i18n-title="tip_help" aria-label="Help">${I.help}</a><button type="button" id="logoutBtn" data-i18n-title="tip_logout" aria-label="Log out">${I.logout}</button></div>`;
  }

  // Dues Desk has no sign-in yet, so "log out" means: forget this browser's session id and start a new, empty one.
  // It asks first, because the dues of the old session are no longer shown afterwards.
  function logoutDialog() {
    if ($('#logoutModal')) return;
    const m = document.createElement('div');
    m.className = 'modal'; m.id = 'logoutModal';
    m.innerHTML = `<div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="loTitle"><h3 id="loTitle">${esc(t('out_title'))}</h3><p class="hint" style="margin:0;font-size:14px;line-height:1.55">${esc(t('out_body'))}</p>
      <div class="modal-actions"><button type="button" class="btn light" id="loStay">${esc(t('out_stay'))}</button><button type="button" class="btn dark" id="loGo">${I.logout}${esc(t('out_go'))}</button></div></div>`;
    document.body.appendChild(m);
    const close = () => { m.remove(); document.removeEventListener('keydown', esc_); };
    const esc_ = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', esc_);
    m.addEventListener('click', (e) => { if (e.target === m) close(); });
    $('#loStay', m).onclick = close; $('#loStay', m).focus();
    $('#loGo', m).onclick = () => {
      try { localStorage.removeItem('dd_sid'); localStorage.removeItem('dd_notified'); sessionStorage.removeItem('dd_intro'); } catch { /* nothing to clear */ }
      location.href = '/';
    };
  }

  function buildHeader() {
    // Overview, Calendar, Messages, Invoices, then Contacts, Goals and Settings. (The old "dues" list icon is gone; Buyers is now Contacts.)
    const rail = [['overview', '/'], ['calendar', '/calendar'], ['messages', '/messages'], ['invoices', '/invoices'], ['contacts', '/contacts'], ['goals', '/goals'], ['settings', '/settings']];
    const tabs = [['overview', '/'], ['activity', '/activity'], ['manage', '/manage'], ['program', '/program'], ['account', '/account'], ['reports', '/reports']];
    const tip = { overview: 'tip_overview', voice: 'tip_voice', calendar: 'tip_calendar', messages: 'tip_messages', invoices: 'tip_invoices', contacts: 'tip_contacts', goals: 'tip_goals', settings: 'tip_settings' };
    $('#rail').innerHTML = `
      <div class="theme" role="group" aria-label="Theme">
        <button id="themeLight" data-i18n-title="tip_light" aria-label="Light">${I.sun}</button>
        <button id="themeDark" data-i18n-title="tip_dark" aria-label="Dark">${I.moon}</button>
      </div>
      <nav class="rail-nav">${rail.map(([k, h]) => `<a href="${h}" class="${k === page ? 'on' : ''}" data-i18n-title="${tip[k]}" aria-label="${k}">${I[k]}</a>`).join('')}</nav>
      ${railBottom()}`;
    $('#topbar').innerHTML = `
      <a class="pill brand" href="/"><span class="logo" aria-hidden="true">₹</span><strong>Dues Desk</strong></a>
      <nav class="pill tabs" id="tabs" aria-label="Sections">${tabs.map(([k, h]) => `<a href="${h}" class="${k === page ? 'on' : ''}" data-i18n="nav_${k}"></a>`).join('')}</nav>
      <div class="pill who">
        <div class="lang" role="group" aria-label="Language">${I18N.switcher()}</div>
        <span class="avatar" id="whoAv" aria-hidden="true">MS</span>
        <span class="who-text"><b id="whoName"></b><small id="whoSub"></small></span>
      </div>`;
    const strip = $('#tabs'), cur = $('#tabs a.on');   // on a phone the tab strip scrolls: bring the current page into view
    const center = () => { strip.scrollLeft += cur.getBoundingClientRect().left - strip.getBoundingClientRect().left - (strip.clientWidth - cur.offsetWidth) / 2; };
    if (strip && cur) { requestAnimationFrame(center); setTimeout(center, 250); window.addEventListener('load', center); }   // again after the text and fonts are in
  }

  function applyStatic() {
    document.documentElement.lang = I18N.lang;
    document.querySelectorAll('[data-i18n]').forEach((e) => { e.textContent = t(e.dataset.i18n); });
    document.querySelectorAll('[data-i18n-title]').forEach((e) => { e.title = t(e.dataset.i18nTitle); });
    document.querySelectorAll('[data-i18n-ph]').forEach((e) => { e.placeholder = t(e.dataset.i18nPh); });
    for (const l of I18N.codes) { const b = $('#' + l); if (b) { b.classList.toggle('on', l === I18N.lang); b.setAttribute('aria-pressed', l === I18N.lang); } }
  }

  function setTheme(v) {
    document.documentElement.dataset.theme = v; store.set('dd_theme', v);
    $('#themeLight').setAttribute('aria-pressed', v === 'light'); $('#themeDark').setAttribute('aria-pressed', v === 'dark');
  }

  if ($('#rail') && $('#topbar')) {
    buildHeader();
    $('#themeLight').onclick = () => setTheme('light'); $('#themeDark').onclick = () => setTheme('dark');
    setTheme(document.documentElement.dataset.theme || 'light');
    for (const l of I18N.codes) if ($('#' + l)) $('#' + l).onclick = () => { I18N.lang = l; store.set('dd_lang', l); applyStatic(); renderWho(); renderers.forEach((fn) => fn()); renderBell(); };
  }

  // ---- your saved settings: shop name in the header, switches used by the bell and by the pages ----
  let S = null;
  const shop = () => (S && (S.profile.shop || S.profile.name)) || t('profile_name');
  function renderWho() {
    const b = $('#whoName'); if (!b) return;
    const p = (S && S.profile) || {}, name = shop();
    b.textContent = name;
    $('#whoSub').textContent = (p.shop && p.name) ? p.name : (p.email || t('profile_sub'));
    const w = name.trim().split(/\s+/); $('#whoAv').textContent = ((w[0]?.[0] || '') + (w[1]?.[0] || '')).toUpperCase() || 'MS';
  }
  renderWho();
  const whenSettings = api('/api/settings').then((r) => { S = r; Shell.settings = r; renderWho(); return r; }).catch(() => null);
  const setSettings = (r) => { S = r; Shell.settings = r; renderWho(); };

  // ---- printing / saving ----
  function printHtml(title, html) {   // a clean document in a hidden frame -> print dialog -> "Save as PDF"; the title is the suggested file name
    const f = document.createElement('iframe'), old = document.title;
    f.setAttribute('aria-hidden', 'true'); f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
    f.onload = () => {
      try { document.title = title; f.contentWindow.focus(); f.contentWindow.print(); } catch { toast(t('inv_print_fail')); }
      setTimeout(() => { document.title = old; f.remove(); }, 1500);
    };
    f.srcdoc = html; document.body.appendChild(f);
  }
  function downloadCsv(name, rows) {   // rows: array of arrays. A BOM keeps Hindi names readable in Excel.
    const cell = (v) => { v = String(v ?? ''); if (/^[=+\-@]/.test(v)) v = "'" + v; return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };   // a leading = + - @ would run as a formula in Excel
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['\ufeff' + rows.map((r) => r.map(cell).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }));
    a.download = name; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  // ---- reminder bell ----
  const who = $('.who');
  let cal = null;
  if (who) {
    who.insertAdjacentHTML('afterbegin', `<button class="bell" id="bell" aria-haspopup="true" aria-expanded="false" aria-label="Reminders">${I.bell}<i class="bell-dot" id="bellDot" hidden></i></button><div class="bell-pop" id="bellPop" hidden></div>`);
    $('#bell').onclick = (e) => { e.stopPropagation(); const p = $('#bellPop'); p.hidden = !p.hidden; $('#bell').setAttribute('aria-expanded', !p.hidden); };
    document.addEventListener('click', (e) => { if (!e.target.closest('#bellPop') && !e.target.closest('#bell')) { $('#bellPop').hidden = true; $('#bell').setAttribute('aria-expanded', 'false'); } });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { $('#bellPop').hidden = true; $('#bell').setAttribute('aria-expanded', 'false'); } });
    if (!$('#rail')) document.addEventListener('click', (e) => { if (e.target.closest('#hi, #en')) setTimeout(() => { renderBell(); renderWho(); }, 0); });   // dashboard page: its own script switches the language
  }

  const todays = () => ({
    today: cal.items.filter((i) => i.date === cal.today),
    late: cal.items.filter((i) => i.source === 'due' && i.late),
  });

  function itemLine(i) {
    const amt = i.amount == null ? '' : inr(Math.abs(i.amount));
    return `<li><b>${esc(i.title)}</b><span>${esc(i.source === 'due' ? t('type_due') : t('type_' + i.type))}${i.time ? ' · ' + esc(i.time) : ''}${amt ? ' · ' + amt : ''}</span></li>`;
  }

  function renderBell() {
    if (!who || !cal) return;
    const { today, late } = todays(), n = today.length + late.length;
    const dot = $('#bellDot'); dot.hidden = !n; dot.textContent = n > 9 ? '9+' : n;
    $('#bell').setAttribute('aria-label', t('bell_title') + (n ? ` (${n})` : ''));
    const section = (title, list) => list.length ? `<h4>${esc(title)}</h4><ul>${list.slice(0, 6).map(itemLine).join('')}</ul>` : '';
    const ask = 'Notification' in window && Notification.permission === 'default';
    $('#bellPop').innerHTML = `<p class="bell-head">${esc(t('bell_title'))}</p>${n ? section(t('bell_today'), today) + section(t('bell_late'), late) : `<p class="bell-none">${esc(t('bell_none'))}</p>`}
      ${ask ? `<button class="bell-enable" id="bellEnable">${esc(t('bell_enable'))}</button>` : ''}
      <a class="bell-open" href="/calendar">${esc(t('bell_open'))}</a>`;
    const b = $('#bellEnable'); if (b) b.onclick = () => Notification.requestPermission().then(renderBell);
  }

  function notify(title, body) {
    toast(body ? `${title} · ${body}` : title);
    try { if ('Notification' in window && Notification.permission === 'granted' && (!S || S.channels.alerts)) new Notification(title, { body: body || '' }); } catch { /* some browsers only allow it from a service worker */ }
  }

  // "remind me on that day": a timed entry fires once when its time has come; payments due today get one summary per day
  function remindToday() {
    if (S && !S.controls.remindDue) return;   // "Remind me on the due date" is switched off on the Manage page
    let seen = {}; try { seen = JSON.parse(store.get('dd_notified') || '{}'); } catch { /* start fresh */ }
    const now = new Date(), { today } = todays(), keep = {};
    let hhmm = `${pad(now.getHours())}:${pad(now.getMinutes())}`;
    try {   // Settings > General > Time zone decides what "now" means for timed reminders
      const tz = window.DDPrefs && DDPrefs.get().tz;
      if (tz) hhmm = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: tz }).format(now);
    } catch { /* unknown zone: keep the device clock */ }
    for (const i of today) if (i.source === 'manual' && i.time && i.time <= hhmm) { keep[i.id] = cal.today; if (seen[i.id] !== cal.today) notify(t('bell_event', { title: i.title }), i.amount == null ? '' : inr(Math.abs(i.amount))); }
    const dues = today.filter((i) => i.source === 'due');
    if (dues.length) { keep.daily = cal.today; if (seen.daily !== cal.today) notify(t('bell_toast_today', { n: dues.length }), dues.slice(0, 3).map((i) => i.title).join(', ')); }
    store.set('dd_notified', JSON.stringify(keep));
  }

  async function refreshBell() {
    if (!who) return;
    try { cal = await api('/api/calendar'); } catch { return; }
    await whenSettings;
    renderBell(); remindToday();
  }
  refreshBell();
  setInterval(refreshBell, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshBell(); });

  document.addEventListener('click', (e) => { if (e.target.closest('#logoutBtn')) logoutDialog(); });   // works for the dashboard's own rail too

  const qrUrl = (v) => `/api/settings/qr?sid=${encodeURIComponent(sid)}&v=${encodeURIComponent(v)}`;
  const qrImg = (v) => `<img src="${qrUrl(v)}" alt="UPI scanner" onerror="this.remove()" style="display:block;width:min(220px,100%);height:auto;margin:8px 0;border-radius:8px;background:#fff">`;
  window.Shell = { qrImg, t, $, esc, api, inr, inr2, fmt, loc, isoOf, pad, toast, I, av, sid, store, onRender, applyStatic, refreshBell, shop, whenSettings, setSettings, printHtml, downloadCsv, settings: null, setTheme, logoutDialog, railBottom, modal };
})();
