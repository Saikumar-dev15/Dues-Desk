// Dues Desk dashboard.
// Reads /api/dashboard (numbers built from the same dues the voice assistant keeps) and draws five sections:
//   hero (total pending + payment details), stats (4 numbers), chart (dues by week), buyers (who to chase), table (every due).
(() => {
  'use strict';
  const { t } = I18N;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // ---- storage shared with the voice page (same keys as frontend/js/app.js) ----
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };
  const sid = store.get('dd_sid') || (() => { const v = crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now(); store.set('dd_sid', v); return v; })();
  I18N.lang = store.get('dd_lang');

  // ---- formatting ----
  const inr = (n) => '₹' + new Intl.NumberFormat('en-IN').format(Math.round(n));
  const plural = (base, n) => t(n === 1 ? base + '_one' : base + '_many', { n });   // plural('dues', 1) -> "1 due"
  const loc = () => I18N.locale;
  const fmtDate = (iso, o = { day: 'numeric', month: 'short' }) => new Intl.DateTimeFormat(loc(), o).format(new Date(iso + 'T00:00:00'));

  // ---- small icons ----
  const I = {
    alert: '<svg viewBox="0 0 24 24"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2.5h6"/></svg>',
    week: '<svg viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>',
    later: '<svg viewBox="0 0 24 24"><path d="M6 3h12M6 21h12M7 3c0 6 10 6 10 9s-10 3-10 9"/></svg>',
    chat: '<svg viewBox="0 0 24 24"><path d="M4 5h16v11H9l-5 4z"/><path d="m9 10 2 2 4-4"/></svg>',
    upi: '<svg viewBox="0 0 24 24"><path d="M6 20 10 4h4l-2 8 6-8h4"/><path d="M3 20h10"/></svg>',
    bank: '<svg viewBox="0 0 24 24"><path d="M3 9 12 4l9 5M5 10v8M10 10v8M14 10v8M19 10v8M3 20h18"/></svg>',
    qr: '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 14h3v3h-3zM20 14v.01M14 20h3M20 17v4"/></svg>',
    plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
    mic: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
    send: '<svg viewBox="0 0 24 24"><path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/></svg>',
  };

  let data = null, filter = 'all';

  // ---------- sections ----------
  function renderGreeting() {
    const h = new Date().getHours();
    $('#greeting').textContent = t(h < 12 ? 'greet_morning' : h < 17 ? 'greet_afternoon' : 'greet_evening');
    $('#greetSub').textContent = t('greet_sub');
    if (data) $('#updated').textContent = t('updated', { time: new Intl.DateTimeFormat(loc(), { hour: 'numeric', minute: '2-digit' }).format(new Date(data.asOf)) });
  }

  function payTile(kind, p) {
    const label = t('pay_' + kind), missing = p.status === 'missing';
    const value = p.id || '—';   // UPI id, or bank name + last digits, as saved on the Manage page
    return `<div class="tile ${missing ? 'missing' : ''}">
      <span class="tile-ico">${I[kind]}</span>
      <b class="tile-name">${esc(label)}</b>
      <span class="tile-val">${esc(value)}</span>
      <span class="tile-st st-${p.status}"><i></i>${t('st_' + p.status)}</span>
      ${missing ? `<a class="mini" href="/manage" title="${esc(t('pay_soon'))}">${I.plus}${t('pay_add')}</a>` : ''}
    </div>`;
  }

  function renderHero() {
    const d = data, late = d.overdue.count, pay = d.payments;
    $('#hero').innerHTML = `
      <div class="hero-top">
        <div><p class="label">${t('hero_title')}</p><p class="big">${inr(d.total.amount)}</p></div>
        <span class="chip ${late ? 'chip-red' : 'chip-green'}">${late ? `${late} · ${t('f_overdue')}` : t('chip_ontime')}</span>
      </div>
      <p class="meta">${plural('dues', d.total.count)} · ${plural('buyers', d.total.buyers)}</p>
      <div class="hero-actions">
        <a class="btn dark" href="/?sage=1" data-sage="add">${I.mic}${t('btn_add')}</a>
        <a class="btn light" href="/?sage=1" data-sage="remind">${I.send}${t('btn_remind')}</a>
      </div>
      <div class="pay" id="payments">
        <div class="pay-head"><div><b>${t('pay_title')}</b><span>${t('pay_sub')}</span></div><em>${t('pay_ready', { n: pay.ready })}</em></div>
        <div class="tiles">${payTile('upi', pay.upi)}${payTile('bank', pay.bank)}${payTile('qr', pay.qr)}</div>
        <p class="pay-note">${t('pay_note')}</p>
      </div>`;
  }

  function renderStats() {
    const d = data;
    const dues = (n) => plural('dues', n);
    const cards = [
      { cls: 'accent', ico: I.alert, title: t('card_overdue'), v: d.overdue.amount, chip: dues(d.overdue.count),
        sub: d.overdue.count ? t('sub_oldest', { n: d.overdue.maxLate }) : t('sub_none_late') },
      { ico: I.week, title: t('card_week'), v: d.week.amount, chip: dues(d.week.count) },
      { ico: I.later, title: t('card_later'), v: d.later.amount, chip: dues(d.later.count) },
      { ico: I.chat, title: t('card_promises'), v: d.promises.amount, chip: dues(d.promises.count),
        sub: d.promises.count ? t('sub_replied', { n: d.promises.count }) : t('sub_no_replies') },
    ];
    $('#stats').innerHTML = cards.map((c) => `
      <article class="stat ${c.cls || ''}">
        <header><span>${esc(c.title)}</span><i class="ico">${c.ico}</i></header>
        <b class="val">${inr(c.v)}</b>
        <footer><span class="chip">${esc(c.chip)}</span>${c.sub ? `<span class="sub">${esc(c.sub)}</span>` : ''}</footer>
      </article>`).join('');
  }

  function renderChart() {
    const weeks = data.weeks.map((w) => {
      const label = w.edge === 'before' ? t('earlier') : fmtDate(w.start) + (w.edge === 'after' ? '+' : '');
      return { ...w, label, tip: `${label} · ${inr(w.amount)} · ${plural('dues', w.count)}` };
    });
    $('#chart').innerHTML = `
      <header class="card-head"><div><h3>${t('chart_title')}</h3><p>${t('chart_sub')}</p></div></header>
      <div class="legend"><span><i class="sw sw-late"></i>${t('leg_overdue')}</span><span><i class="sw sw-up"></i>${t('leg_upcoming')}</span></div>
      ${Charts.bars(weeks)}`;
  }

  function renderBuyers() {
    const d = data, c = d.chase;
    const chase = c
      ? `<div class="chase"><div><small>${t('chase_title')}</small><b>${esc(c.buyer)}</b><span>${t('chase_line', { amount: inr(c.amount), n: c.late })}</span><em>${t('tone_' + c.tone)}</em></div><a class="btn accent" href="/?sage=1" data-sage="remind">${I.send}${t('chase_btn')}</a></div>`
      : `<div class="chase ok"><small>${t('chase_title')}</small><span>${t('none_late')}</span></div>`;
    const list = d.byBuyer.slice(0, 6).map((b) => `
      <li><div class="row"><span class="name">${esc(b.buyer)}</span><b>${inr(b.amount)}</b></div>
        <div class="track"><i class="${b.late ? 'late' : ''}" style="width:${Math.max(3, Math.round(b.share * 100))}%"></i></div></li>`).join('');
    $('#buyers').innerHTML = `<header class="card-head"><div><h3>${t('buyers_title')}</h3></div></header>${chase}<ul class="blist">${list}</ul>`;
  }

  function statusChip(r) {
    if (r.status === 'overdue') return `<span class="st st-late">${t('s_overdue', { n: r.late })}</span>`;
    if (r.status === 'today') return `<span class="st st-soon">${t('s_today')}</span>`;
    return `<span class="st ${r.status === 'soon' ? 'st-soon' : 'st-later'}">${t('s_soon', { n: r.in })}</span>`;
  }

  const FILTERS = { all: () => true, overdue: (r) => r.status === 'overdue', week: (r) => r.status === 'today' || r.status === 'soon', later: (r) => r.status === 'later' };

  function renderTable() {
    const rows = data.rows.filter(FILTERS[filter]);
    const chips = Object.keys(FILTERS).map((k) => `<button class="f ${k === filter ? 'on' : ''}" data-f="${k}">${t('f_' + k)}</button>`).join('');
    let body;
    if (!data.rows.length) body = `<div class="empty"><p>${t('empty')}</p><a class="btn dark" href="/?sage=1" data-sage="add">${I.mic}${t('empty_btn')}</a></div>`;
    else if (!rows.length) body = `<div class="empty"><p>${t('empty_filter')}</p></div>`;
    else body = `<div class="scroll"><table><thead><tr><th>${t('col_ref')}</th><th>${t('col_buyer')}</th><th>${t('col_for')}</th><th class="r">${t('col_amount')}</th><th>${t('col_date')}</th><th>${t('col_status')}</th></tr></thead><tbody>${rows.map((r) => `
        <tr><td class="ref">${r.ref}</td>
          <td><b>${esc(r.buyer)}</b>${r.sample ? `<span class="tag">${t('sample')}</span>` : ''}</td>
          <td>${esc(r.reason) || '—'}</td><td class="r"><b>${inr(r.amount)}</b></td>
          <td>${fmtDate(r.date, { day: 'numeric', month: 'short', year: 'numeric' })}${r.newPromise ? `<small class="np">${t('s_new', { date: fmtDate(r.newPromise) })}</small>` : ''}</td>
          <td>${statusChip(r)}</td></tr>`).join('')}</tbody></table></div>`;
    $('#dues').innerHTML = `<header class="card-head"><div><h3>${t('tbl_title')}</h3></div><div class="filters">${chips}</div></header>${body}`;
  }

  function render() { renderGreeting(); if (!data) return; renderHero(); renderStats(); renderChart(); renderBuyers(); renderTable(); }

  // ---------- static text, language, theme ----------
  function applyStatic() {
    document.documentElement.lang = I18N.lang;
    document.querySelectorAll('[data-i18n]').forEach((e) => { e.textContent = t(e.dataset.i18n); });
    document.querySelectorAll('[data-i18n-title]').forEach((e) => { e.title = t(e.dataset.i18nTitle); });
    for (const l of I18N.codes) { const b = $('#' + l); if (b) { b.classList.toggle('on', l === I18N.lang); b.setAttribute('aria-pressed', l === I18N.lang); } }
  }
  // Only the languages this person picked at sign-up get a button (the same list every other page uses); one language = nothing to switch.
  { const bar = document.querySelector('.lang'); if (bar) { bar.innerHTML = I18N.switcher(); bar.style.display = bar.innerHTML ? '' : 'none'; } }
  for (const l of I18N.codes) if ($('#' + l)) $('#' + l).onclick = () => { I18N.lang = l; store.set('dd_lang', l); applyStatic(); render(); };

  function setTheme(v) {
    document.documentElement.dataset.theme = v; store.set('dd_theme', v);
    $('#themeLight').setAttribute('aria-pressed', v === 'light'); $('#themeDark').setAttribute('aria-pressed', v === 'dark');
  }
  $('#themeLight').onclick = () => setTheme('light'); $('#themeDark').onclick = () => setTheme('dark');
  setTheme(document.documentElement.dataset.theme || 'light');

  $('#dues').addEventListener('click', (e) => { const b = e.target.closest('[data-f]'); if (b) { filter = b.dataset.f; renderTable(); } });

  // ---------- loading ----------
  async function load() {
    try {
      const r = await fetch('/api/dashboard?sid=' + encodeURIComponent(sid), { cache: 'no-store' });
      if (!r.ok) throw new Error(r.status);
      data = await r.json(); window.DDData = data;
      $('#error').hidden = true; document.body.classList.remove('loading');
      render();
    } catch {
      document.body.classList.remove('loading');
      const e = $('#error'); e.textContent = t('err'); e.hidden = false;
    }
  }
  // you add a due on the voice page, come back to this tab, and the numbers are already fresh
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
  addEventListener('pageshow', (e) => { if (e.persisted) load(); });

  // ---------- top tabs follow the section you are looking at ----------
  const tabs = [...document.querySelectorAll('.rail-nav a[href^="#"]')];   // the top tabs are page links now; only the side rail follows the scroll
  const mark = (id) => tabs.forEach((a) => a.classList.toggle('on', a.getAttribute('href') === '#' + id));
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) mark(e.target.id); }), { rootMargin: '-25% 0px -60% 0px' });
    ['overview', 'buyers', 'dues', 'payments'].forEach((id) => { const el = document.getElementById(id); if (el) io.observe(el); });
    new MutationObserver(() => { const p = document.getElementById('payments'); if (p && !p.dataset.spy) { p.dataset.spy = 1; io.observe(p); } }).observe($('#hero'), { childList: true });
  }

  document.addEventListener('dd:changed', load);   // Sage saved something: refresh the numbers beside it
  document.body.classList.add('loading');
  applyStatic(); render(); load();
})();
