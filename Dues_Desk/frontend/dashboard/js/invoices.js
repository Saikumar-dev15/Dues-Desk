// Invoices page: one invoice per due.
//   Mark as paid -> the due leaves your pending totals everywhere and the invoice gets a PAID stamp (Undo is offered)
//   Remind       -> a payment reminder is posted in that buyer's chat on the Messages page
//   Download     -> opens the print dialog with a clean receipt; choose "Save as PDF"
// Amounts are tax-inclusive: an invoice total always equals the due the buyer promised (see TAX_RATE in dashboard_extras.py).
(() => {
  'use strict';
  const { t, $, esc, api, inr2, loc, isoOf, toast, I, av, onRender, applyStatic } = Shell;
  const inv2 = inr2;

  const SVG = {
    clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
    alert: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16v.01"/></svg>',
    down: '<svg viewBox="0 0 24 24"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/></svg>',
    up: '<svg viewBox="0 0 24 24" width="12" height="12"><path d="M12 19V6m0 0-5 5m5-5 5 5"/></svg>',
  };
  const FILTERS = { all: () => true, paid: (r) => r.status === 'paid', pending: (r) => r.status === 'pending', overdue: (r) => r.status === 'overdue' };

  let invoices = [], summary = null, filter = 'all', selId = new URLSearchParams(location.search).get('id'), justPaid = null, busy = false;

  const date = (iso) => {   // 12 Apr, 2026
    const p = new Intl.DateTimeFormat(loc(), { day: 'numeric', month: 'short', year: 'numeric' }).formatToParts(new Date(iso + 'T00:00:00'));
    const g = (k) => (p.find((x) => x.type === k) || {}).value || '';
    return `${g('day')} ${g('month')}, ${g('year')}`;
  };
  const item = (inv) => (inv.reason ? inv.reason.charAt(0).toUpperCase() + inv.reason.slice(1) : t('inv_goods'));
  const get = (id) => invoices.find((x) => x.id === id);

  // ---------- three numbers ----------
  function renderStats() {
    const s = summary;
    const card = (cls, ico, title, d, sub) => `<article class="inv-stat ${cls}"><header><span class="inv-ico">${ico}</span><span>${esc(title)}</span></header><b class="val">${inr2(d.amount)}</b><small>${sub}</small></article>`;
    const count = (n) => t('inv_count', { n });
    const paidSub = s.paid.change == null ? count(s.paid.count)
      : `<span class="chg ${s.paid.change < 0 ? 'down' : ''}">${s.paid.change < 0 ? '↓' : '↑'} ${Math.abs(s.paid.change)}%</span>${t('inv_vs')}`;
    $('#stats').innerHTML =
      card('s-amber', SVG.clock, t('inv_outstanding'), s.outstanding, count(s.outstanding.count)) +
      card('s-green', I.check, t('inv_paid'), s.paid, paidSub) +
      card('s-red', SVG.alert, t('inv_overdue'), s.overdue, s.overdue.count ? t('inv_nudge', { n: s.overdue.count }) : count(0));
  }

  // ---------- list ----------
  function renderList() {
    const rows = invoices.filter(FILTERS[filter]);
    const tabs = Object.keys(FILTERS).map((k) => `<button data-f="${k}" aria-pressed="${k === filter}">${t(k === 'all' ? 'inv_all' : 'inv_f_' + k)}<i>${invoices.filter(FILTERS[k]).length}</i></button>`).join('');
    const body = !invoices.length ? `<div class="inv-empty"><p>${t('inv_empty')}</p></div>`
      : !rows.length ? `<div class="inv-empty"><p>${t('inv_empty_filter')}</p></div>`
      : `<div class="irows">${rows.map((r) => `
        <button class="irow ${r.id === selId ? 'sel' : ''}" data-id="${r.id}" aria-current="${r.id === selId}">
          ${av(r.buyer)}
          <span class="ir-main"><b>${esc(r.buyer)}${r.sample ? `<span class="tag-s">${t('sample')}</span>` : ''}</b><small>${esc(r.number)} · ${t('inv_due', { date: esc(date(r.due)) })}</small></span>
          <span class="ir-right"><span class="ir-amt">${inr2(r.total)}</span><span class="badge b-${r.status}">${t('ist_' + r.status)}</span></span>
        </button>`).join('')}</div>`;
    $('#list').innerHTML = `<div class="itabs" role="group">${tabs}</div>${body}`;
  }

  // ---------- invoice detail ----------
  function renderView() {
    const inv = get(selId), box = $('#view');
    if (!inv) { box.innerHTML = `<div class="inv-empty"><p>${t(invoices.length ? 'inv_pick' : 'inv_empty')}</p></div>`; return; }
    const paid = inv.status === 'paid';
    box.innerHTML = `
      <div class="doc">
        <div class="doc-top">
          <div class="doc-brand"><span class="av logo-av" aria-hidden="true">₹</span><div><b>Dues Desk</b><small>${esc(Shell.shop())}</small></div></div>
          <div class="doc-no"><small>${t('inv_invoice')}</small><b>${esc(inv.number)}</b></div>
        </div>
        <div class="doc-meta">
          <div class="to"><small>${t('inv_billed')}</small><b>${esc(inv.buyer)}</b></div>
          <div class="dates"><div><small>${t('inv_issued')}</small><b>${esc(date(inv.issued))}</b></div><div><small>${t('inv_dueL')}</small><b>${esc(date(inv.due))}</b></div></div>
          ${paid ? `<span class="stamp ${justPaid === inv.id ? 'slam' : ''}" aria-label="${esc(t('ist_paid'))}">${t('inv_stamp')}</span>` : ''}
        </div>
        <table class="items">
          <thead><tr><th>${t('inv_item')}</th><th class="r">${t('inv_qty')}</th><th class="r">${t('inv_rate')}</th><th class="r">${t('inv_amount')}</th></tr></thead>
          <tbody><tr><td class="desc">${esc(item(inv))}</td><td class="r">1</td><td class="r">${inr2(inv.subtotal)}</td><td class="r">${inr2(inv.subtotal)}</td></tr></tbody>
        </table>
        <div class="sums">
          <div><span>${t('inv_subtotal')}</span><b>${inr2(inv.subtotal)}</b></div>
          <div><span>${t('inv_tax', { n: inv.taxRate })}</span><b>${inr2(inv.tax)}</b></div>
          <div class="total"><span>${t('inv_total')}</span><b>${inr2(inv.total)}</b></div>
        </div>
        <div class="istat ${inv.status}"><i></i>${t('ist_' + inv.status)}</div>
        <div class="ibtns">
          ${paid ? '' : `<button class="btn primary" data-act="paid">${I.check}${t('inv_markpaid')}</button><button class="btn out" data-act="remind">${I.bell}${t('inv_remind')}</button>`}
          <button class="btn out" data-act="download">${SVG.down}${t('inv_download')}</button>
        </div>
      </div>`;
  }

  function render() { if (!summary) return; renderStats(); renderList(); renderView(); }
  onRender(render);

  function apply(r) {
    invoices = r.invoices; summary = r.summary;
    if (!get(selId)) selId = (invoices.filter(FILTERS[filter])[0] || invoices[0] || {}).id || null;
    render(); Shell.refreshBell();
  }

  // ---------- actions ----------
  const safe = (k) => !!(Shell.settings && Shell.settings.safety[k]);   // Account > Safety checks
  const refused = (e) => (e.code === 'paused' ? t('rem_paused') : e.code === 'no_channel' ? t('rem_nochan') : I18N.t('wa_err_' + e.code) !== 'wa_err_' + e.code ? t('wa_err_' + e.code) : t('inv_err'));
  async function markPaid(inv) {
    if (safe('confirmPaid') && !confirm(t('safe_ask_paid', { number: inv.number, amount: inv2(inv.total) }))) return;
    if (busy) return; busy = true;
    try {
      justPaid = inv.id; apply(await api('/api/invoices/paid', { method: 'POST', body: { id: inv.id } }));
      toast(t('inv_toast_paid', { number: inv.number }), { label: t('inv_undo'), fn: () => undo(inv) });
    } catch { toast(t('inv_err')); }
    busy = false;
  }
  async function undo(inv) {
    try { justPaid = null; apply(await api('/api/invoices/undo', { method: 'POST', body: { id: inv.id } })); toast(t('inv_toast_undo', { number: inv.number })); }
    catch { toast(t('inv_err')); }
  }
  async function remind(inv) {
    if (safe('confirmRemind') && !confirm(t('safe_ask_remind', { buyer: inv.buyer }))) return;
    if (busy) return; busy = true;
    try {
      const r = await api('/api/invoices/remind', { method: 'POST', body: { id: inv.id, lang: I18N.lang } });
      toast(t(r.via === 'whatsapp' ? 'wa_reminded' : r.via === 'demo' ? 'wa_reminded_demo' : r.via === 'no_phone' ? 'wa_reminded_nophone' : 'msg_reminded', { buyer: r.buyer }), { label: t('inv_open_chat'), fn: () => { location.href = '/messages?thread=' + encodeURIComponent(r.thread); } });
    } catch (e) { toast(refused(e)); }
    busy = false;
  }

  // Download: a clean receipt in a hidden frame -> print dialog -> "Save as PDF". Paid invoices get the PAID stamp.
  function receipt(inv) {
    const paid = inv.status === 'paid', L = (k, p) => esc(t(k, p));
    return `<!doctype html><html lang="${I18N.lang}"><head><meta charset="utf-8"><title>${esc(inv.number)} · ${esc(inv.buyer)}</title><style>
      @page { margin: 14mm; } * { box-sizing: border-box; }
      body { margin: 0; font: 14px/1.5 Inter, 'Noto Sans Devanagari', system-ui, -apple-system, 'Segoe UI', sans-serif; color: #121214; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
      .doc { max-width: 720px; margin: 0 auto; padding: 8px; position: relative; }
      .top, .meta { display: flex; justify-content: space-between; gap: 20px; } .top { padding-bottom: 16px; border-bottom: 1px dashed #bbb; }
      .brand { display: flex; align-items: center; gap: 12px; } .logo { width: 42px; height: 42px; border-radius: 50%; background: #E8532A; color: #fff; display: grid; place-items: center; font-weight: 700; font-size: 20px; }
      small { color: #777; display: block; font-size: 12px; } b { font-weight: 600; } .r { text-align: right; } .big { font-size: 22px; font-weight: 700; }
      .meta { padding: 18px 0; position: relative; } .meta .r > div + div { margin-top: 10px; }
      table { width: 100%; border-collapse: collapse; } th { text-align: left; font-size: 11px; letter-spacing: .06em; color: #777; padding: 10px 0; border-bottom: 1px solid #ddd; } th.r, td.r { text-align: right; } td { padding: 14px 0; }
      .sums { margin-top: 6px; border-top: 1px solid #ddd; padding-top: 10px; margin-left: auto; width: 270px; } .sums div { display: flex; justify-content: space-between; padding: 3px 0; color: #555; }
      .sums .total { color: #121214; font-weight: 700; font-size: 17px; margin-top: 6px; }
      .status { margin-top: 18px; display: flex; align-items: center; gap: 8px; } .dot { width: 8px; height: 8px; border-radius: 50%; background: ${paid ? '#1F9D57' : inv.status === 'overdue' ? '#DE4444' : '#B7791F'}; }
      .stamp { position: absolute; right: 34px; top: 12px; transform: rotate(-12deg); color: #1F9D57; border: 3px solid #1F9D57; border-radius: 12px; padding: 3px 14px 4px; font: 800 26px/1.1 Inter, sans-serif; letter-spacing: .12em; opacity: .9; }
      .foot { margin-top: 30px; color: #777; font-size: 12px; }
    </style></head><body><div class="doc">
      <div class="top"><div class="brand"><span class="logo">₹</span><div><b>Dues Desk</b><small>${esc(Shell.shop())}</small></div></div><div class="r"><small>${L(paid ? 'inv_receipt' : 'inv_invoice')}</small><b class="big">${esc(inv.number)}</b></div></div>
      <div class="meta"><div><small>${L('inv_billed')}</small><b>${esc(inv.buyer)}</b></div>
        <div class="r"><div><small>${L('inv_issued')}</small><b>${esc(date(inv.issued))}</b></div><div><small>${L('inv_dueL')}</small><b>${esc(date(inv.due))}</b></div></div>
        ${paid ? `<div class="stamp">${L('inv_stamp')}</div>` : ''}</div>
      <table><thead><tr><th>${L('inv_item')}</th><th class="r">${L('inv_qty')}</th><th class="r">${L('inv_rate')}</th><th class="r">${L('inv_amount')}</th></tr></thead>
        <tbody><tr><td>${esc(item(inv))}</td><td class="r">1</td><td class="r">${inr2(inv.subtotal)}</td><td class="r">${inr2(inv.subtotal)}</td></tr></tbody></table>
      <div class="sums"><div><span>${L('inv_subtotal')}</span><span>${inr2(inv.subtotal)}</span></div><div><span>${L('inv_tax', { n: inv.taxRate })}</span><span>${inr2(inv.tax)}</span></div><div class="total"><span>${L('inv_total')}</span><span>${inr2(inv.total)}</span></div></div>
      <div class="status"><i class="dot"></i>${L('ist_' + inv.status)}${paid && inv.paidAt ? ` · ${L('inv_paid_on', { date: date(inv.paidAt) })}` : ''}</div>
      <p class="foot">Dues Desk</p></div></body></html>`;
  }
  const download = (inv) => Shell.printHtml(inv.number + ' ' + inv.buyer, receipt(inv));

  // ---------- new invoice ----------
  function openModal() {
    const d = new Date(); d.setDate(d.getDate() + 7);
    const buyers = [...new Set(invoices.map((i) => i.buyer))];
    const m = $('#modal');
    m.innerHTML = `<form class="modal-card" id="mForm" novalidate>
      <h3 id="mTitle">${t('inv_modal')}</h3>
      <label>${t('inv_f_buyer')}<input class="inp" name="buyer" list="buyerList" maxlength="60" autocomplete="off" required><datalist id="buyerList">${buyers.map((b) => `<option value="${esc(b)}">`).join('')}</datalist></label>
      <div class="row2"><label>${t('inv_f_amount')}<input class="inp" name="amount" inputmode="decimal" placeholder="₹" autocomplete="off" required></label>
        <label>${t('inv_f_due')}<input class="inp" name="due" type="date" value="${isoOf(d)}" required></label></div>
      <label>${t('inv_f_for')}<input class="inp" name="reason" maxlength="60" autocomplete="off"></label>
      <p class="err" id="mErr" hidden></p>
      <div class="modal-actions"><button type="button" class="btn outline" id="mCancel">${t('inv_cancel')}</button><button class="btn dark" type="submit">${t('inv_create')}</button></div>
    </form>`;
    m.hidden = false; m.querySelector('[name=buyer]').focus();
  }
  function closeModal() { $('#modal').hidden = true; $('#modal').innerHTML = ''; $('#newInv').focus(); }

  $('#newInv').onclick = openModal;
  $('#modal').addEventListener('click', (e) => { if (e.target === $('#modal') || e.target.closest('#mCancel')) closeModal(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#modal').hidden) closeModal(); });
  $('#modal').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = new FormData(e.target), err = $('#mErr'), btn = e.target.querySelector('[type=submit]');
    btn.disabled = true;
    try {
      const r = await api('/api/invoices/new', { method: 'POST', body: Object.fromEntries(f) });
      filter = 'all'; selId = r.created; apply(r); closeModal();
      toast(t('inv_created', { number: get(r.created).number }));
      if (matchMedia('(max-width: 999px)').matches) $('#view').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (x) { err.textContent = x.status === 400 ? t('inv_bad') : t('inv_err'); err.hidden = false; btn.disabled = false; }
  });

  // ---------- events ----------
  $('#list').addEventListener('click', (e) => {
    const tab = e.target.closest('[data-f]'), row = e.target.closest('[data-id]');
    if (tab) { filter = tab.dataset.f; renderList(); }
    else if (row) { selId = row.dataset.id; justPaid = null; renderList(); renderView(); if (matchMedia('(max-width: 999px)').matches) $('#view').scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  });
  $('#view').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]'), inv = get(selId);
    if (!b || !inv) return;
    if (b.dataset.act === 'paid') markPaid(inv); else if (b.dataset.act === 'remind') remind(inv); else download(inv);
  });

  // ---------- start ----------
  async function load() {
    try { apply(await api('/api/invoices')); } catch { toast(t('err')); }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !busy) load(); });
  applyStatic(); load();
  Shell.whenSettings.then(() => render());   // shop name on the invoice comes from your profile
  if (new URLSearchParams(location.search).get('new')) openModal();   // /invoices?new=1 from the Activity page
})();
