// Shared by the Calendar, Messages and Invoices pages (and the dashboard):
//   * header + left rail for the three new pages (the dashboard keeps its own markup)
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
  const loc = () => (I18N.lang === 'hi' ? 'hi-IN' : 'en-IN');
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

  function buildHeader() {
    const rail = [['overview', '/'], ['voice', '/voice'], ['calendar', '/calendar'], ['messages', '/messages'], ['invoices', '/invoices'], ['dues', '/#dues'], ['buyers', '/#buyers'], ['payments', '/#payments']];
    const tabs = [['overview', '/'], ['activity', '/activity'], ['manage', '/manage'], ['program', '/program'], ['account', '/account'], ['reports', '/reports']];
    const tip = { overview: 'tip_overview', voice: 'tip_voice', dues: 'tip_dues', buyers: 'tip_buyers', payments: 'tip_payments', calendar: 'tip_calendar', messages: 'tip_messages', invoices: 'tip_invoices' };
    $('#rail').innerHTML = `
      <div class="theme" role="group" aria-label="Theme">
        <button id="themeLight" data-i18n-title="tip_light" aria-label="Light">${I.sun}</button>
        <button id="themeDark" data-i18n-title="tip_dark" aria-label="Dark">${I.moon}</button>
      </div>
      <nav class="rail-nav">${rail.map(([k, h]) => `<a href="${h}" class="${k === page ? 'on' : ''}" data-i18n-title="${tip[k]}" aria-label="${k}">${I[k]}</a>`).join('')}</nav>`;
    $('#topbar').innerHTML = `
      <a class="pill brand" href="/"><span class="logo" aria-hidden="true">₹</span><strong>Dues Desk</strong></a>
      <nav class="pill tabs" id="tabs" aria-label="Sections">${tabs.map(([k, h]) => `<a href="${h}" class="${k === page ? 'on' : ''}" data-i18n="nav_${k}"></a>`).join('')}</nav>
      <div class="pill who">
        <div class="lang" role="group" aria-label="Language"><button id="hi">हिन्दी</button><button id="en">English</button></div>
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
    for (const l of ['hi', 'en']) { const b = $('#' + l); if (b) { b.classList.toggle('on', l === I18N.lang); b.setAttribute('aria-pressed', l === I18N.lang); } }
  }

  function setTheme(v) {
    document.documentElement.dataset.theme = v; store.set('dd_theme', v);
    $('#themeLight').setAttribute('aria-pressed', v === 'light'); $('#themeDark').setAttribute('aria-pressed', v === 'dark');
  }

  if ($('#rail') && $('#topbar')) {
    buildHeader();
    $('#themeLight').onclick = () => setTheme('light'); $('#themeDark').onclick = () => setTheme('dark');
    setTheme(document.documentElement.dataset.theme || 'light');
    for (const l of ['hi', 'en']) $('#' + l).onclick = () => { I18N.lang = l; store.set('dd_lang', l); applyStatic(); renderWho(); renderers.forEach((fn) => fn()); renderBell(); };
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
    const now = new Date(), hhmm = `${pad(now.getHours())}:${pad(now.getMinutes())}`, { today } = todays(), keep = {};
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

  window.Shell = { t, $, esc, api, inr, inr2, fmt, loc, isoOf, pad, toast, I, av, sid, store, onRender, applyStatic, refreshBell, shop, whenSettings, setSettings, printHtml, downloadCsv, settings: null };
})();
