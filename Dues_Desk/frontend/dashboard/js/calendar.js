// Calendar page: a month grid of promised payment dates (from your dues) plus your own bills and reminders.
// Data comes from /api/calendar. Your own entries are saved with POST /api/calendar; dues cannot be edited here (mark them paid on Invoices).
(() => {
  'use strict';
  const { t, $, esc, api, inr, fmt, loc, isoOf, toast, I, store, onRender, applyStatic, refreshBell } = Shell;

  const TYPES = ['bill', 'income', 'transfer', 'subscription', 'reminder', 'travel'];
  const ICON = {
    bill: '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/></svg>',
    income: '<svg viewBox="0 0 24 24"><path d="M12 4v12m0 0-4-4m4 4 4-4M5 20h14"/></svg>',
    transfer: '<svg viewBox="0 0 24 24"><path d="M4 8h15l-3-3M20 16H5l3 3"/></svg>',
    subscription: '<svg viewBox="0 0 24 24"><path d="M4 12a8 8 0 0 1 14-5l2 2M20 12a8 8 0 0 1-14 5l-2-2M20 4v5h-5M4 20v-5h5"/></svg>',
    reminder: I.bell,
    travel: '<svg viewBox="0 0 24 24"><rect x="4" y="8" width="16" height="12" rx="2"/><path d="M9 8V5h6v3M4 13h16"/></svg>',
  };
  const CLOCK = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>';
  const CHEV = (d) => `<svg viewBox="0 0 24 24"><path d="${d}"/></svg>`;

  let items = [], today = isoOf(new Date()), sel = today;
  let view = { y: +today.slice(0, 4), m: +today.slice(5, 7) - 1 };
  const draft = { title: '', time: '09:00', amount: '', type: 'reminder' };

  const signed = (a) => (a == null ? '' : (a < 0 ? '−' : a > 0 ? '+' : '') + inr(Math.abs(a)));
  const label = (i) => (i.source === 'due' ? t('type_due') : i.source === 'promise' ? t('type_promise') : t('type_' + i.type));
  const byDate = () => items.reduce((m, i) => ((m[i.date] ||= []).push(i), m), {});

  // ---------- month grid ----------
  function renderMonth() {
    const ws = window.DDPrefs ? DDPrefs.weekStartIndex() : 1;   // 0 Sunday, 1 Monday, 6 Saturday
    const first = new Date(view.y, view.m, 1), start = new Date(view.y, view.m, 1 - ((first.getDay() - ws + 7) % 7));   // week starts on the day chosen in Settings > General (Monday by default), 6 rows always
    const map = byDate(), prefix = `${view.y}-${String(view.m + 1).padStart(2, '0')}`;
    const net = items.filter((i) => i.date.startsWith(prefix) && i.amount != null && i.type !== 'reminder').reduce((s, i) => s + i.amount, 0);
    const title = new Intl.DateTimeFormat(loc(), { month: 'short', year: 'numeric' }).format(first);
    const dow = [...Array(7)].map((_, k) => `<span>${new Intl.DateTimeFormat(loc(), { weekday: 'short' }).format(new Date(2024, 0, ws + k))}</span>`).join('');   // 1 Jan 2024 is a Monday, so day ws + k has weekday number (ws + k) % 7

    let cells = '';
    for (let k = 0; k < 42; k++) {
      const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + k), iso = isoOf(d), list = map[iso] || [];
      const shown = list.slice(0, 2).map((i) => `<span class="ev t-${i.type}${i.late ? ' late' : ''}" title="${esc(i.title)}">${esc(i.title)}</span>`).join('');
      const more = list.length > 2 ? `<span class="ev-more">${t('cal_more', { n: list.length - 2 })}</span>` : '';
      const cls = ['cell', d.getMonth() !== view.m && 'out', iso === today && 'today', iso === sel && 'sel'].filter(Boolean).join(' ');
      cells += `<button class="${cls}" data-d="${iso}" aria-pressed="${iso === sel}" aria-label="${esc(fmt(iso, { weekday: 'long', day: 'numeric', month: 'long' }))}${list.length ? ', ' + t('cal_items', { n: list.length }) : ''}"><span class="n">${d.getDate()}</span><div class="evs">${shown}${more}</div></button>`;
    }
    $('#calCard').innerHTML = `
      <div class="cal-head">
        <div><h2>${esc(title)}</h2><p class="net">${t('cal_net')}: <b class="${net < 0 ? 'neg' : net > 0 ? 'pos' : ''}">${net < 0 ? '−' : net > 0 ? '+' : ''}${inr(Math.abs(net))}</b></p></div>
        <div class="cal-nav">
          <button class="today-btn" data-nav="today">${t('cal_today')}</button>
          <button class="icon-btn" data-nav="-1" aria-label="${esc(t('cal_prev'))}">${CHEV('m15 5-7 7 7 7')}</button>
          <button class="icon-btn" data-nav="1" aria-label="${esc(t('cal_next'))}">${CHEV('m9 5 7 7-7 7')}</button>
        </div>
      </div>
      <div class="cal-dow">${dow}</div><div class="cal-cells">${cells}</div>`;
  }

  // ---------- selected day ----------
  function itemRow(i) {
    const body = `<span class="it-ico">${ICON[i.type]}</span>
      <span class="it-main"><b>${esc(i.title)}</b><small>${i.time ? esc(i.time) + ' · ' : ''}${esc(label(i))}${i.late ? ' · ' + t('cal_late') : ''}</small></span>
      ${i.amount == null ? '' : `<span class="it-amt ${i.amount > 0 && i.type !== 'reminder' ? 'pos' : ''}">${i.type === 'reminder' ? inr(Math.abs(i.amount)) : signed(i.amount)}</span>`}`;
    if (i.source === 'manual') return `<li class="it t-${i.type}">${body}<button class="it-del" data-del="${i.id}" aria-label="${esc(t('cal_delete'))}">${I.close}</button></li>`;
    return `<li><a class="it t-${i.type}${i.late ? ' late' : ''}" href="/invoices?id=${encodeURIComponent(i.invoice)}">${body}</a></li>`;   // a due: opens its invoice
  }

  function renderDay() {
    const list = (byDate()[sel] || []);
    const keepFocus = document.activeElement && document.activeElement.id;
    $('#dayCard').innerHTML = `
      <div class="day-head"><h3>${esc(fmt(sel, { weekday: 'short', day: 'numeric', month: 'short' }))}</h3>${sel === today ? `<span class="chip-today">${t('cal_today')}</span>` : ''}</div>
      <p class="day-sub">${list.length ? t('cal_items', { n: list.length }) : t('cal_empty_day')}</p>
      ${list.length ? `<ul class="day-list">${list.map(itemRow).join('')}</ul>` : ''}
      <div class="add">
        <input class="inp" id="addTitle" maxlength="80" autocomplete="off" placeholder="${esc(t('cal_add_ph'))}" value="${esc(draft.title)}">
        <div class="add-row">
          <label class="time-wrap"><input class="inp" id="addTime" type="time" value="${draft.time}" aria-label="${esc(t('cal_time'))}">${CLOCK}</label>
          <input class="inp" id="addAmt" inputmode="decimal" autocomplete="off" placeholder="${esc(t('cal_amount'))}" value="${esc(draft.amount)}" aria-label="${esc(t('cal_amount'))}">
        </div>
        <div class="type-chips" role="group">${TYPES.map((k) => `<button class="tc" data-type="${k}" aria-pressed="${k === draft.type}">${t('type_' + k)}</button>`).join('')}</div>
        <button class="btn-add" id="addBtn" ${draft.title.trim() ? '' : 'disabled'}>${I.plus}<span>${t('cal_add_btn', { date: fmt(sel, { day: 'numeric', month: 'short' }) })}</span></button>
      </div>`;
    if (keepFocus && $('#' + keepFocus)) $('#' + keepFocus).focus();
  }

  // ---------- coming up next ----------
  function renderNext() {
    const list = items.filter((i) => i.date >= today).slice(0, 5);
    $('#nextCard').innerHTML = `<h3>${t('cal_next_title')}</h3>` + (list.length ? list.map((i) => `
      <div class="nx"><span class="nx-date"><b>${+i.date.slice(8)}</b><small>${esc(fmt(i.date, { month: 'short' }))}</small></span>
        <span class="nx-main"><b>${esc(i.title)}</b><small>${esc(fmt(i.date, { weekday: 'short' }))} · ${i.time ? esc(i.time) : esc(label(i))}</small></span>
        ${i.amount == null ? '' : `<span class="nx-amt ${i.amount > 0 && i.type !== 'reminder' ? 'pos' : ''}">${i.type === 'reminder' ? inr(Math.abs(i.amount)) : signed(i.amount)}</span>`}</div>`).join('') : `<p class="next-none">${t('cal_next_none')}</p>`);
  }

  function render() { renderMonth(); renderDay(); renderNext(); }
  onRender(render);

  function select(iso) {
    sel = iso;
    const y = +iso.slice(0, 4), m = +iso.slice(5, 7) - 1;
    if (y !== view.y || m !== view.m) view = { y, m };
    render();
  }

  // ---------- actions ----------
  async function add() {
    const title = draft.title.trim();
    if (!title) return;
    try {
      const r = await api('/api/calendar', { method: 'POST', body: { date: sel, time: draft.time || '09:00', type: draft.type, title, amount: draft.amount.trim() } });
      items = r.items; today = r.today;
      toast(t('cal_added', { date: fmt(sel, { day: 'numeric', month: 'short' }) }));
      draft.title = ''; draft.amount = '';
      render(); refreshBell();
      if ('Notification' in window && Notification.permission === 'default' && !store.get('dd_asked_notif')) { store.set('dd_asked_notif', '1'); Notification.requestPermission().then(() => refreshBell()); }   // so the reminder can reach you on the day
    } catch (e) { toast(e.code === 'bad_amount' ? t('cal_err') : t('err')); }
  }

  async function remove(id) {
    try { const r = await api('/api/calendar/' + encodeURIComponent(id), { method: 'DELETE' }); items = r.items; render(); refreshBell(); toast(t('cal_removed')); }
    catch { toast(t('err')); }
  }

  $('#calCard').addEventListener('click', (e) => {
    const d = e.target.closest('[data-d]'), n = e.target.closest('[data-nav]');
    if (d) select(d.dataset.d);
    else if (n) {
      if (n.dataset.nav === 'today') { view = { y: +today.slice(0, 4), m: +today.slice(5, 7) - 1 }; select(today); return; }
      const nd = new Date(view.y, view.m + +n.dataset.nav, 1); view = { y: nd.getFullYear(), m: nd.getMonth() }; render();
    }
  });
  const day = $('#dayCard');
  day.addEventListener('click', (e) => {
    const ty = e.target.closest('[data-type]'), del = e.target.closest('[data-del]');
    if (ty) { draft.type = ty.dataset.type; day.querySelectorAll('[data-type]').forEach((b) => b.setAttribute('aria-pressed', b === ty)); }
    else if (del) remove(del.dataset.del);
    else if (e.target.closest('#addBtn')) add();
  });
  day.addEventListener('input', (e) => {
    if (e.target.id === 'addTitle') { draft.title = e.target.value; $('#addBtn').disabled = !draft.title.trim(); }
    else if (e.target.id === 'addTime') draft.time = e.target.value;
    else if (e.target.id === 'addAmt') draft.amount = e.target.value;
  });
  day.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.id === 'addTitle') { e.preventDefault(); add(); } });

  // ---------- start ----------
  async function load() {
    try { const r = await api('/api/calendar'); items = r.items; today = r.today; if (sel !== today && !items.length) sel = today; }
    catch { toast(t('err')); }
    render();
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
  applyStatic(); render(); load();
})();
