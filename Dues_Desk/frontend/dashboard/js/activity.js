// Activity page: every invoice, payment and reminder in one searchable, sortable list, plus a live feed.
// Data: /api/activity (rows are built from your dues, paid invoices and the reminders you sent).
(() => {
  'use strict';
  const { t, $, esc, api, inr, loc, toast, I, onRender, applyStatic } = Shell;

  const SVG = {
    doc: '<svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h7"/></svg>',
    in: '<svg viewBox="0 0 24 24"><path d="M12 5v12m0 0-5-5m5 5 5-5"/></svg>',
    out: '<svg viewBox="0 0 24 24"><path d="M7 17 17 7M9 7h8v8"/></svg>',
    clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
    search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/></svg>',
    down: '<svg viewBox="0 0 24 24"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/></svg>',
    chev: '<svg viewBox="0 0 24 24"><path d="m7 10 5 5 5-5"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>',
  };
  const ICON = { payment: [SVG.in, 'green'], invoice: [SVG.doc, 'orange'], reminder: [I.bell, 'amber'] };
  const TABS = { all: () => true, completed: (r) => r.status === 'paid' || r.status === 'done', pending: (r) => r.status === 'pending', overdue: (r) => r.status === 'overdue' };

  let rows = [], stats = null, tab = 'all', q = '', sort = { key: 'at', dir: -1 }, picked = new Set(), shown = 10, loaded = false;

  const title = (r) => t('act_' + r.kind, { buyer: r.buyer });
  const label = (r) => (r.status === 'paid' || r.status === 'done' ? t('act_completed') : t('ist_' + r.status));
  const when = (iso) => {
    const d = new Date(iso), l = loc();
    return `${new Intl.DateTimeFormat(l, { day: 'numeric', month: 'short', year: 'numeric' }).format(d)}, ${new Intl.DateTimeFormat(l, { hour: '2-digit', minute: '2-digit' }).format(d)}`;
  };
  const dot = (st) => (st === 'paid' || st === 'done' ? 'ok' : st === 'overdue' ? 'bad' : 'wait');

  // ---------- four numbers ----------
  function renderStats() {
    const s = stats;
    const chip = (c, fallback) => (c == null ? fallback : `<span class="chg ${c < 0 ? 'down' : ''}">${c < 0 ? '↓' : '↑'} ${Math.abs(c)}%</span>${t('act_vs_last')}`);
    const card = (cls, ico, name, val, sub) => `<article class="inv-stat ${cls}"><header><span class="inv-ico">${ico}</span><span>${esc(name)}</span></header><b class="val">${val}</b><small>${sub}</small></article>`;
    $('#stats').innerHTML =
      card('s-amber', SVG.doc, t('act_s_count'), s.count.value, chip(s.count.change, t('act_s_month', { n: s.count.month }))) +
      card('s-green', SVG.in, t('act_s_in'), inr(s.collected.value), chip(s.collected.change, t('act_s_this'))) +
      card('s-red', SVG.out, t('act_s_late'), inr(s.overdue.value), t('inv_count', { n: s.overdue.count })) +
      card('s-amber', SVG.clock, t('act_s_wait'), s.awaiting.count, t('act_s_hold', { amount: inr(s.awaiting.value) }));
  }

  // ---------- table ----------
  function visible() {
    const ql = q.trim().toLowerCase();
    const list = rows.filter(TABS[tab]).filter((r) => !ql || (r.id + ' ' + r.buyer + ' ' + title(r)).toLowerCase().includes(ql));
    const k = sort.key;
    return list.sort((a, b) => ((k === 'amount' ? (a.amount ?? -1) - (b.amount ?? -1) : a.at < b.at ? -1 : a.at > b.at ? 1 : 0) * sort.dir));
  }

  function renderTable() {
    const list = visible(), part = list.slice(0, shown);
    const tabs = Object.keys(TABS).map((k) => `<button data-tab="${k}" aria-pressed="${k === tab}">${t('act_t_' + k)}<i>${rows.filter(TABS[k]).length}</i></button>`).join('');
    const th = (key, text) => `<th><button class="sort" data-sort="${key}">${text}<span class="${sort.key === key ? 'on' : ''}" style="${sort.key === key && sort.dir > 0 ? 'transform:rotate(180deg)' : ''}">${SVG.chev}</span></button></th>`;
    const body = part.map((r) => {
      const [ico, c] = ICON[r.kind];
      return `<tr class="${picked.has(r.id) ? 'picked' : ''}">
        <td class="ck"><input type="checkbox" data-pick="${r.id}" ${picked.has(r.id) ? 'checked' : ''} aria-label="${esc(r.id)}"></td>
        <td class="mono">${esc(r.id)}</td>
        <td><span class="act-name"><span class="act-ico c-${c}">${ico}</span><span class="act-t">${esc(title(r))}${r.sample ? `<span class="tag-s">${t('sample')}</span>` : ''}</span></span></td>
        <td>${r.amount == null ? '—' : inr(r.amount)}</td>
        <td><span class="sts ${dot(r.status)}"><i></i>${esc(label(r))}</span></td>
        <td class="when">${esc(when(r.at))}</td>
        <td class="mn"><button class="row-more" data-more="${r.id}" aria-label="${esc(t('msg_more'))}" aria-haspopup="true">${SVG.more}</button>
          <div class="row-menu" hidden>${r.invoice ? `<a href="/invoices?id=${encodeURIComponent(r.invoice)}">${t('msg_menu_invoice')}</a>` : ''}<a href="/messages?thread=${encodeURIComponent(r.thread)}">${t('act_open_chat')}</a></div></td>
      </tr>`;
    }).join('');
    $('#table').innerHTML = `
      <div class="act-bar"><div class="itabs" role="group">${tabs}</div>
        <div class="act-tools"><label class="search slim">${SVG.search}<input id="q" type="search" autocomplete="off" placeholder="${esc(t('act_search'))}" value="${esc(q)}" aria-label="${esc(t('act_search'))}"></label>
          <button class="btn outline sm" id="exportCsv">${t('act_export')}${SVG.down}</button></div></div>
      ${list.length ? `<div class="tbl-wrap"><table class="tbl"><thead><tr><th class="ck"><input type="checkbox" id="pickAll" ${part.length && part.every((r) => picked.has(r.id)) ? 'checked' : ''} aria-label="all"></th>
        <th>${t('act_c_id')}</th><th>${t('act_c_act')}</th>${th('amount', t('act_c_price'))}<th>${t('act_c_status')}</th>${th('at', t('act_c_date'))}<th></th></tr></thead><tbody>${body}</tbody></table></div>
        ${list.length > shown ? `<button class="more-btn" id="showMore">${t('act_more', { n: list.length - shown })}</button>` : ''}`
        : `<p class="empty-note">${t(loaded && rows.length ? 'act_none_filter' : 'act_none')}</p>`}`;
    if (document.activeElement && document.activeElement.id === 'q') { /* keep typing */ }
  }

  // ---------- live feed ----------
  function renderFeed() {
    const items = rows.slice(0, 8);
    $('#feed').innerHTML = `<div class="feed-head"><h3>${t('act_feed')}</h3><span class="live"><i></i>${t('act_live')}</span></div>
      ${items.length ? `<ol class="feed">${items.map((r) => { const [ico, c] = ICON[r.kind]; return `<li class="d-${dot(r.status)}"><span class="act-ico c-${c}">${ico}</span>
        <span class="f-main"><b>${esc(title(r))}</b><small>${esc(when(r.at))}</small></span>
        <span class="f-amt ${r.kind === 'payment' ? 'pos' : ''}">${r.amount == null ? '' : (r.kind === 'payment' ? '+' : '') + inr(r.amount)}</span></li>`; }).join('')}</ol>` : `<p class="empty-note">${t('act_none')}</p>`}`;
  }

  function render() { if (!stats) return; renderStats(); renderTable(); renderFeed(); }
  onRender(render);

  // ---------- actions ----------
  function exportCsv() {
    const list = picked.size ? rows.filter((r) => picked.has(r.id)) : visible();
    Shell.downloadCsv('dues-desk-activity.csv', [['ID', 'Activity', 'Buyer', 'Amount', 'Status', 'Date']].concat(list.map((r) => [r.id, title(r), r.buyer, r.amount ?? '', label(r), r.at.replace('T', ' ')])));
  }

  async function remindAll() {
    const late = rows.filter((r) => r.kind === 'invoice' && r.status === 'overdue');
    if (!late.length) return toast(t('act_no_late'));
    const btn = $('#remindAll'); btn.disabled = true;
    let ok = 0, why = null;
    for (const r of late) {
      try { await api('/api/invoices/remind', { method: 'POST', body: { id: r.invoice, lang: I18N.lang } }); ok++; } catch (e) { why = e.code; if (e.code === 'paused' || e.code === 'no_channel') break; }
    }
    btn.disabled = false;
    toast(ok ? t('act_reminded', { n: ok }) : t(why === 'paused' ? 'rem_paused' : why === 'no_channel' ? 'rem_nochan' : 'inv_err'));
    load();
  }

  const table = $('#table');
  table.addEventListener('click', (e) => {
    const tb = e.target.closest('[data-tab]'), so = e.target.closest('[data-sort]'), mo = e.target.closest('[data-more]');
    if (tb) { tab = tb.dataset.tab; shown = 10; renderTable(); }
    else if (so) { const k = so.dataset.sort; sort = { key: k, dir: sort.key === k ? -sort.dir : -1 }; renderTable(); }
    else if (e.target.closest('#showMore')) { shown += 10; renderTable(); }
    else if (e.target.closest('#exportCsv')) exportCsv();
    else if (mo) { const m = mo.nextElementSibling, open = !m.hidden; table.querySelectorAll('.row-menu').forEach((x) => { x.hidden = true; }); m.hidden = open; }
  });
  table.addEventListener('change', (e) => {
    if (e.target.id === 'pickAll') { visible().slice(0, shown).forEach((r) => (e.target.checked ? picked.add(r.id) : picked.delete(r.id))); renderTable(); }
    else if (e.target.dataset.pick) { e.target.checked ? picked.add(e.target.dataset.pick) : picked.delete(e.target.dataset.pick); e.target.closest('tr').classList.toggle('picked', e.target.checked); }
  });
  table.addEventListener('input', (e) => {   // only the table body re-renders, so the search box keeps focus
    if (e.target.id !== 'q') return;
    q = e.target.value; shown = 10; const pos = e.target.selectionStart; renderTable(); const n = $('#q'); n.focus(); n.setSelectionRange(pos, pos);
  });
  document.addEventListener('click', (e) => { if (!e.target.closest('[data-more]') && !e.target.closest('.row-menu')) table.querySelectorAll('.row-menu').forEach((x) => { x.hidden = true; }); });
  $('#remindAll').onclick = remindAll;

  async function load() {
    try { const r = await api('/api/activity'); rows = r.rows; stats = r.stats; loaded = true; render(); } catch { toast(t('err')); }
  }
  applyStatic(); load();
  setInterval(() => { if (!document.hidden) load(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
