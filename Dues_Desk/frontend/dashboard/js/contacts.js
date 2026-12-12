// Contacts page: the people and businesses you deal with. Quick request at the top, a card for each contact below.
//   Request -> creates a normal due for the contact (shows up on Overview, Invoices and Calendar)
//   Send    -> writes "I paid this contact" on your Calendar (nothing is transferred: UPI / bank apps move the money)
// Data comes from /api/contacts (see dashboard_people.py).
(() => {
  'use strict';
  const { t, $, esc, api, inr, fmt, toast, I, av, onRender, applyStatic, modal } = Shell;

  let C = null;                    // { today, contacts: [...] }
  let sel = null, mode = 'req', amount = '', due = '', reason = '';
  let filter = 'all', q = '';
  const WA = '<svg viewBox="0 0 24 24"><path d="M20 12a8 8 0 0 1-11.7 7.1L4 20l1-3.7A8 8 0 1 1 20 12z"/></svg>';

  const get = (id) => (C ? C.contacts.find((c) => c.id === id) : null);
  const plusDays = (iso, n) => { const d = new Date(iso + 'T00:00:00'); d.setDate(d.getDate() + n); return Shell.isoOf(d); };
  const num = () => { const x = parseFloat(String(amount).replace(/,/g, '')); return x > 0 && x <= 1e9 ? x : 0; };
  const motion = () => (window.DDPrefs && DDPrefs.motionOff() ? 'auto' : 'smooth');

  // ---------- quick request ----------
  function renderPeople() {
    const favs = C.contacts.filter((c) => c.fav);
    let shown = (favs.length ? favs : C.contacts).slice(0, 8);
    if (sel && !shown.some((c) => c.id === sel) && get(sel)) shown = shown.concat(get(sel));
    $('#people').innerHTML = shown.map((c) => `<button class="qt-p" data-id="${esc(c.id)}" aria-pressed="${c.id === sel}">${av(c.name, 'mid')}<span class="nm">${esc(c.name.split(' ')[0])}</span></button>`).join('')
      + `<button class="qt-p qt-new" id="qtNew"><span class="plus">${I.plus}</span><span class="nm">${t('qt_new')}</span></button>`;
  }

  function btnLabel() {
    const a = num() ? inr(num()) : '₹0';
    return t(mode === 'req' ? 'qt_btn_req' : 'qt_btn_send', { amount: a });
  }

  function renderBox() {
    const c = get(sel);
    const row = c
      ? `${av(c.name)}<div><small>${t(mode === 'req' ? 'qt_from_req' : 'qt_to_send')}</small><b>${esc(c.name)}</b></div>`
      : `<div><small>&nbsp;</small><b>${t('qt_pick')}</b></div>`;
    $('#qbox').innerHTML = `
      <div class="qt-to">${row}
        <div class="seg2 qt-mode" role="group">
          <button data-mode="req" aria-pressed="${mode === 'req'}">${t('qt_mode_req')}</button><button data-mode="send" aria-pressed="${mode === 'send'}">${t('qt_mode_send')}</button>
        </div>
      </div>
      <div class="amt-wrap"><span>₹</span><input id="qAmt" inputmode="decimal" autocomplete="off" maxlength="12" placeholder="0" value="${esc(amount)}" aria-label="${esc(t('qt_title'))}"></div>
      <div class="chips-row" id="qChips">${[500, 1000, 2500, 5000].map((v) => `<button data-v="${v}" aria-pressed="${num() === v}">₹${new Intl.NumberFormat('en-IN').format(v)}</button>`).join('')}</div>
      ${mode === 'req' ? `<div class="qt-row"><label for="qDue">${t('qt_due')}</label><input class="inp" id="qDue" type="date" min="${C.today}" value="${esc(due)}"></div>
      <div class="qt-row"><label for="qWhy">${t('qt_reason')}</label><input class="inp" id="qWhy" maxlength="60" value="${esc(reason)}"></div>` : ''}
      <button class="btn dark" id="qGo" ${c && num() ? '' : 'disabled'}>${I.send}<span id="qGoT">${esc(btnLabel())}</span></button>
      <p class="qt-note">${t('qt_note')}</p>`;
  }

  function sync() { const b = $('#qGo'); if (!b) return; $('#qGoT').textContent = btnLabel(); b.disabled = !(get(sel) && num()); $('#qChips').querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', String(num() === Number(x.dataset.v)))); }

  function pick(id, m) {
    sel = id; if (m) mode = m;
    renderPeople(); renderBox();
    $('#quick').scrollIntoView({ behavior: motion(), block: 'center' });
    setTimeout(() => { const a = $('#qAmt'); if (a) a.focus({ preventScroll: true }); }, 50);
  }

  $('#people').addEventListener('click', (e) => {
    if (e.target.closest('#qtNew')) return openForm(null);
    const b = e.target.closest('[data-id]'); if (b) { sel = b.dataset.id; renderPeople(); renderBox(); }
  });
  $('#qbox').addEventListener('input', (e) => {
    if (e.target.id === 'qAmt') { amount = e.target.value.replace(/[^\d.,]/g, ''); if (amount !== e.target.value) e.target.value = amount; sync(); }
    else if (e.target.id === 'qDue') due = e.target.value;
    else if (e.target.id === 'qWhy') reason = e.target.value;
  });
  $('#qbox').addEventListener('click', async (e) => {
    const m = e.target.closest('[data-mode]'), ch = e.target.closest('#qChips [data-v]');
    if (m) { mode = m.dataset.mode; renderBox(); return; }
    if (ch) { amount = ch.dataset.v; $('#qAmt').value = amount; sync(); return; }
    if (!e.target.closest('#qGo')) return;
    const c = get(sel);
    if (!c || !num()) return toast(t('ct_bad_amount'));
    if (mode === 'req' && !due) return toast(t('ct_bad_due'));
    const btn = $('#qGo'); btn.disabled = true;
    try {
      if (mode === 'req') {
        C = await api('/api/contacts/request', { method: 'POST', body: { id: c.id, amount: num(), due, reason } });
        toast(t('qt_done_req', { amount: inr(num()), name: c.name, number: C.number }));
      } else {
        C = await api('/api/contacts/send', { method: 'POST', body: { id: c.id, amount: num() } });
        toast(t('qt_done_send', { amount: inr(num()), name: c.name }));
      }
      amount = ''; reason = ''; renderAll(); Shell.refreshBell();
    } catch (x) { toast(t(x.code === 'bad_amount' || x.code === 'bad_input' ? 'ct_bad_amount' : 'inv_err')); btn.disabled = false; }
  });

  // ---------- list ----------
  function visible() {
    const k = q.trim().toLowerCase();
    return C.contacts.filter((c) => (filter === 'fav' ? c.fav : filter === 'biz' ? c.type === 'business' : true)
      && (!k || `${c.name} ${c.phone} ${c.upi}`.toLowerCase().includes(k)));
  }

  function renderTabs() {
    const n = { all: C.contacts.length, fav: C.contacts.filter((c) => c.fav).length, biz: C.contacts.filter((c) => c.type === 'business').length };
    $('#ctTabs').innerHTML = [['all', 'ct_all'], ['fav', 'ct_fav'], ['biz', 'ct_biz']].map(([k, key]) => `<button data-f="${k}" aria-pressed="${filter === k}">${t(key)}<em>${n[k]}</em></button>`).join('');
  }

  function metaLine(c) {
    if (c.owed > 0) return `<div class="meta2 ${c.late ? 'late' : 'owes'}">${t(c.late ? 'ct_late' : 'ct_owes', { amount: inr(c.owed) })}</div>`;
    if (c.last) return `<div class="meta2">${t('ct_last_' + c.last.kind, { amount: inr(c.last.amount), date: fmt(c.last.at.slice(0, 10)) })}</div>`;
    return `<div class="meta2">${t('ct_none')}</div>`;
  }

  function renderGrid() {
    const list = visible();
    if (!list.length) { $('#grid').innerHTML = `<p class="hint" style="grid-column:1/-1;text-align:center;padding:28px 0">${t(C.contacts.length ? 'ct_empty_filter' : 'ct_empty')}</p>`; return; }
    $('#grid').innerHTML = list.map((c, i) => `
      <article class="ct enter" style="--i:${Math.min(i, 9)}" data-id="${esc(c.id)}">
        <button class="edit" data-edit="${esc(c.id)}" aria-label="${esc(t('ct_edit'))}" title="${esc(t('ct_edit'))}">${I.edit}</button>
        <button class="star" data-fav="${esc(c.id)}" aria-pressed="${c.fav}" aria-label="${esc(t('ct_star'))}" title="${esc(t('ct_star'))}">${I.star}</button>
        ${av(c.name, 'big')}
        <h3>${esc(c.name)}${c.sample ? `<span class="tag-s">${t('ct_sample')}</span>` : ''}</h3>
        <div class="handle">${esc(c.upi || t('ct_no_upi'))}</div>
        <div class="wa-line ${c.wa ? 'on' : ''}" title="${esc(c.wa ? t('ct_wa_on') : '')}">${c.phone ? `${WA}${esc(c.phone)}` : esc(t('ct_no_wa'))}</div>
        <span class="kind tag-s" style="margin-left:0">${t(c.type === 'business' ? 'ct_business' : 'ct_person')}</span>
        ${metaLine(c)}
        <div class="acts">
          <button class="btn dark" data-act="send" data-id="${esc(c.id)}">${I.send}${t('ct_send')}</button>
          <button class="btn light" data-act="req" data-id="${esc(c.id)}">${t('ct_request')}</button>
          <button class="circ" data-chat="${esc(c.id)}" aria-label="${esc(t('ct_chat'))}" title="${esc(t('ct_chat'))}">${I.chat}</button>
        </div>
      </article>`).join('');
  }

  $('#ctTabs').addEventListener('click', (e) => { const b = e.target.closest('[data-f]'); if (b) { filter = b.dataset.f; renderTabs(); renderGrid(); } });
  $('#ctSearch').addEventListener('input', (e) => { q = e.target.value; renderGrid(); });
  $('#grid').addEventListener('click', async (e) => {
    const act = e.target.closest('[data-act]'), fav = e.target.closest('[data-fav]'), ed = e.target.closest('[data-edit]'), chat = e.target.closest('[data-chat]');
    if (act) return pick(act.dataset.id, act.dataset.act);
    if (chat) { location.href = `/messages?thread=${encodeURIComponent(chat.dataset.chat)}`; return; }
    if (ed) return openForm(get(ed.dataset.edit));
    if (fav) {
      const c = get(fav.dataset.fav);
      try { C = await api('/api/contacts/fav', { method: 'POST', body: { id: c.id, value: !c.fav } }); renderAll(); } catch { toast(t('inv_err')); }
    }
  });

  // ---------- add / edit dialog ----------
  function openForm(c) {
    let kind = c ? c.type : 'person';
    const m = modal(`<form class="modal-card" novalidate><h3>${t(c ? 'ct_modal_edit' : 'ct_modal_new')}</h3>
      <label>${t('ct_f_name')}<input class="inp" name="name" maxlength="60" autocomplete="off" value="${esc(c ? c.name : '')}" ${c && !c.manual ? 'disabled' : ''}></label>
      <div><div class="hint" style="margin:0 0 6px;font-weight:500">${t('ct_f_type')}</div><div class="seg2" id="kindSeg"><button type="button" data-k="person">${t('ct_person')}</button><button type="button" data-k="business">${t('ct_business')}</button></div></div>
      <div class="row2"><label>${t('ct_f_phone')}<input class="inp" name="phone" inputmode="tel" maxlength="20" autocomplete="off" placeholder="+91 98765 43210" value="${esc(c ? c.phone : '')}"></label>
      <label>${t('ct_f_upi')}<input class="inp" name="upi" maxlength="60" autocomplete="off" placeholder="name@bank" value="${esc(c ? c.upi : '')}"></label></div>
      <p class="wa-note">${t('wa_phone_hint')} ${t('wa_consent')}</p>
      <p class="err" id="cErr" hidden></p>
      <div class="modal-actions">${c && c.manual ? `<button type="button" class="danger-link" id="cDel">${t('ct_delete')}</button>` : ''}<button type="submit" class="btn dark">${t('ct_save')}</button></div></form>`);
    const seg = () => m.el.querySelectorAll('#kindSeg button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.k === kind)));
    seg();
    const err = (key) => { const p = m.el.querySelector('#cErr'); p.textContent = t(key); p.hidden = false; };
    m.el.querySelector('#kindSeg').onclick = (e) => { const b = e.target.closest('[data-k]'); if (b) { kind = b.dataset.k; seg(); } };
    const nameEl = m.el.querySelector('[name=name]'); if (!nameEl.disabled) nameEl.focus();
    m.el.querySelector('form').onsubmit = async (e) => {
      e.preventDefault();
      const f = Object.fromEntries(new FormData(e.target)), btn = e.target.querySelector('[type=submit]'); btn.disabled = true;
      try {
        if (c) { C = await api('/api/contacts/update', { method: 'POST', body: { id: c.id, type: kind, phone: f.phone, upi: f.upi } }); toast(t('ct_saved')); }
        else { C = await api('/api/contacts', { method: 'POST', body: { name: f.name, type: kind, phone: f.phone, upi: f.upi } }); sel = C.created; toast(t('ct_added', { name: String(f.name).trim() })); }
        m.close(); renderAll();
      } catch (x) { err(x.code === 'exists' ? 'ct_exists' : ['bad_input', 'bad_phone', 'bad_upi'].includes(x.code) ? 'ct_bad' : 'inv_err'); btn.disabled = false; }
    };
    const del = m.el.querySelector('#cDel');
    if (del) del.onclick = async () => {
      if (!confirm(t('ct_del_ask', { name: c.name }))) return;
      try { C = await api(`/api/contacts/${encodeURIComponent(c.id)}`, { method: 'DELETE' }); if (sel === c.id) sel = null; m.close(); renderAll(); toast(t('ct_deleted')); }
      catch (x) { err(x.code === 'in_use' ? 'ct_in_use' : 'inv_err'); }
    };
  }
  $('#addContact').onclick = () => openForm(null);

  // ---------- load ----------
  function renderAll() {
    if (!C) return;
    if (sel && !get(sel)) sel = null;
    if (!sel && C.contacts.length) sel = (C.contacts.find((c) => c.fav) || C.contacts[0]).id;
    if (!due) due = plusDays(C.today, 7);
    renderPeople(); renderBox(); renderTabs(); renderGrid();
  }
  onRender(renderAll);

  async function load() { try { C = await api('/api/contacts'); renderAll(); } catch { toast(t('err')); } }
  applyStatic(); load();
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !document.querySelector('.modal')) load(); });
})();
