// Messages page: one chat per buyer, plus a "Dues Desk" chat for notifications.
// Data comes from /api/messages. Sending text or a file is saved on the server with the rest of your session.
// WhatsApp: when the buyer has a phone number (Contacts) every message and reminder is also delivered to their WhatsApp,
// the buyer's replies and the delivery ticks (sent / delivered / read) come back into this chat (see whatsapp.py).
// The page asks /api/messages/pulse every 3 seconds and reloads the chats only when something changed.
(() => {
  'use strict';
  const { t, $, esc, api, inr, loc, toast, I, sid, onRender, applyStatic } = Shell;

  const SVG = {
    clip: '<svg viewBox="0 0 24 24"><path d="m20 11-8.5 8.5a5 5 0 0 1-7-7L13 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L14 7"/></svg>',
    smile: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M8.5 14a4 4 0 0 0 7 0M9 9.5v.01M15 9.5v.01"/></svg>',
    send: '<svg viewBox="0 0 24 24"><path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><circle cx="12" cy="5" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="12" cy="19" r="1.6"/></svg>',
    back: '<svg viewBox="0 0 24 24"><path d="m15 5-7 7 7 7"/></svg>',
    file: '<svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5"/></svg>',
    wa: '<svg viewBox="0 0 24 24"><path d="M20 12a8 8 0 0 1-11.7 7.1L4 20l1-3.7A8 8 0 1 1 20 12z"/></svg>',
  };
  const TICK = {
    sent: '<svg viewBox="0 0 16 12"><path d="m3 6.5 3 3L13 2.5"/></svg>',
    double: '<svg viewBox="0 0 16 12"><path d="m1 6.5 3 3 6.5-7M6.5 8.5l1 1L14 2.5"/></svg>',
    failed: '<svg viewBox="0 0 16 12"><path d="M8 1.5v5.5M8 10v.1"/></svg>',
  };
  const EMOJI = ['😀', '😊', '😂', '🙏', '👍', '👌', '🙌', '💯', '✅', '❌', '⏰', '📅', '💰', '💸', '🧾', '📄', '📞', '🤝', '😅', '😢', '🔔', '⭐', '🎉', '❤️'];
  const MAX_FILE = 1_500_000;

  let threads = [], selId = null, filter = 'all', q = '', draft = '', busy = false, loaded = false, ver = null;
  const mobile = matchMedia('(max-width: 899px)');
  const get = (id) => threads.find((x) => x.id === id);

  // ---------- WhatsApp helpers ----------
  const has = (k) => I18N.t(k) !== k;
  const waErr = (e) => (has('wa_err_' + e.code) ? t('wa_err_' + e.code) : t('msg_fail'));     // why a send was refused
  const failReason = (err) => (err && has('wa_err_' + err.kind) ? t('wa_err_' + err.kind) : '');
  const sig = (th) => th.messages.length + '|' + th.messages.map((m) => (m.wa ? m.wa.status : '')).join('');   // changes when a tick changes
  function ticks(m) {   // ✓ sent, ✓✓ delivered, blue ✓✓ read, ! not delivered (only on messages you sent through WhatsApp)
    const w = m.from === 'me' && m.wa;
    if (!w) return '';
    const icon = TICK[w.status === 'sent' ? 'sent' : w.status === 'failed' ? 'failed' : 'double'];
    return `<span class="ticks ${esc(w.status)}" role="img" aria-label="${esc(t('wa_' + w.status))}" title="${esc(t('wa_' + w.status))}">${icon}</span>`;
  }
  function chip(th) {
    const w = th.wa;
    if (!w || !w.linked) return '';
    const until = w.open && w.until ? t('wa_open_until', { time: clock(new Date(w.until)) }) : '';
    const tag = w.mode === 'demo' ? 'a href="/whatsapp"' : 'span';      // in test mode the chip leads to the Connect page
    return `<${tag} class="wa-chip ${w.mode === 'demo' ? 'demo' : ''}" title="${esc(w.mode === 'demo' ? t('wa_banner_demo') : until)}">${SVG.wa}${esc(t(w.mode === 'demo' ? 'wa_chip_demo' : 'wa_chip', { phone: w.phone }))}</${tag.split(' ')[0]}>`;
  }
  function banner(th) {   // one short line above the composer that explains what WhatsApp will do with the next message
    const w = th.wa;
    if (!w) return '';
    const box = (cls, txt, btn = '') => `<div class="wa-banner ${cls}"><span>${esc(txt)}</span>${btn}</div>`;
    if (w.mode === 'off') return box('', t('wa_banner_off'), `<a class="wa-btn" href="/whatsapp">${t('wc_title')}</a>`);
    if (!w.linked) return box('', t('wa_banner_nophone', { name: th.name }), `<a class="wa-btn" href="/contacts">${t('wa_banner_nophone_btn')}</a>`);
    if (!w.open) return box('warn', t('wa_banner_closed'), `<span class="wa-btns">${th.invoice ? `<button type="button" class="wa-btn" data-act="remind">${t('msg_menu_remind')}</button>` : ''}<button type="button" class="wa-btn ghost" data-act="wa">${t('msg_menu_wa')}</button>${w.mode === 'demo' ? `<a class="wa-btn ghost" href="/whatsapp">${t('wc_title')}</a>` : ''}</span>`);
    return w.mode === 'demo' ? box('', t('wa_banner_demo'), `<a class="wa-btn" href="/whatsapp">${t('wc_title')}</a>`) : '';
  }

  // ---------- helpers ----------
  const avatar = (th, cls = '') => (th.system ? `<span class="av logo-av ${cls}" aria-hidden="true">₹</span>` : Shell.av(th.name, cls));
  const sameDay = (a, b) => a.toDateString() === b.toDateString();
  const clock = (d) => new Intl.DateTimeFormat(loc(), { hour: '2-digit', minute: '2-digit' }).format(d);
  function listStamp(iso) {
    const d = new Date(iso), now = new Date(), days = Math.floor((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
    if (days <= 0) return clock(d);
    if (days === 1) return t('msg_yesterday');
    if (days < 7) return new Intl.DateTimeFormat(loc(), { weekday: 'short' }).format(d);
    return new Intl.DateTimeFormat(loc(), { day: 'numeric', month: 'short' }).format(d);
  }
  function dayLabel(d) {
    const now = new Date(), y = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    return sameDay(d, now) ? t('msg_today') : sameDay(d, y) ? t('msg_yesterday') : new Intl.DateTimeFormat(loc(), { day: 'numeric', month: 'long', year: 'numeric' }).format(d);
  }
  const size = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1e3)) + ' KB');
  function text(m) {   // built-in messages carry a key, so they follow the language switch; typed ones carry their own text
    if (m.key) return t(m.key, { ...(m.p || {}), ...(m.p && m.p.amount != null ? { amount: inr(m.p.amount) } : {}) });
    if (m.kind === 'file') return '📎 ' + m.file.name;
    return m.text || '';
  }
  const preview = (th) => { const m = th.last; return !m ? t('msg_nomsgs') : (m.from === 'me' ? t('msg_you', { text: text(m).split('\n')[0] }) : text(m).split('\n')[0]); };

  // ---------- chat list ----------
  function renderList() {
    const ql = q.trim().toLowerCase();
    const list = threads.filter((x) => (filter === 'all' || x.unread > 0) && (!ql || x.name.toLowerCase().includes(ql) || (x.last && text(x.last).toLowerCase().includes(ql))));
    $('#chats').innerHTML = list.length ? list.map((x) => `
      <button class="chat-row ${x.id === selId ? 'sel' : ''}" data-id="${x.id}" aria-current="${x.id === selId}">
        ${avatar(x)}
        <span class="cr-main">
          <span class="cr-top"><b>${esc(x.name)}</b>${x.last ? `<time>${esc(listStamp(x.last.at))}</time>` : ''}</span>
          <span class="cr-bot"><span>${esc(preview(x))}</span>${x.unread ? `<i class="badge-n" aria-label="${x.unread} unread">${x.unread}</i>` : ''}</span>
        </span>
      </button>`).join('') : `<p class="list-none">${t('msg_none')}</p>`;
    $('#fAll').setAttribute('aria-pressed', filter === 'all'); $('#fUnread').setAttribute('aria-pressed', filter === 'unread');
  }

  // ---------- open chat ----------
  function sub(th) {
    if (th.system) return `<small>${t('msg_sys_sub')}</small>`;
    if (!th.owed) return `<small>${t('msg_clear')}</small>`;
    return `<small class="${th.late ? 'late' : ''}">${th.late ? t('msg_pending_late', { amount: inr(th.owed), n: th.late }) : t('msg_pending', { amount: inr(th.owed) })}</small>`;
  }

  function bubble(m) {
    const d = new Date(m.at), me = m.from === 'me', w = m.wa || {};
    let inner;
    if (m.kind === 'file') inner = `<a class="file" href="/api/messages/file?sid=${encodeURIComponent(sid)}&id=${encodeURIComponent(m.file.id)}" download="${esc(m.file.name)}"><span class="file-ico">${SVG.file}</span><span><b>${esc(m.file.name)}</b><small>${size(m.file.size)}</small></span></a>`;
    else inner = `${m.kind === 'reminder' ? `<span class="tag-rem">${I.bell}${t('msg_reminder')}</span>` : ''}${w.quick ? `<span class="tag-quick">${esc(t('wa_quick'))}</span>` : ''}<p>${esc(text(m))}</p>`;
    const fail = me && w.status === 'failed' ? `<span class="wa-fail">${esc(t('wa_failed_hint', { reason: failReason(w.err) }))}</span>` : '';
    return `<div class="bub ${me ? 'me' : ''}">${inner}${fail}<time>${esc(clock(d))}${ticks(m)}</time></div>`;
  }

  function renderBody(stick) {
    const th = get(selId), box = $('#chatBody');
    if (!th || !box) return;
    const near = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    let html = '', last = null;
    for (const m of th.messages) {
      const d = new Date(m.at);
      if (!last || !sameDay(d, last)) html += `<span class="day-pill">${esc(dayLabel(d))}</span>`;
      last = d; html += bubble(m);
    }
    box.innerHTML = html || `<p class="chat-empty">${t('msg_nomsgs')}</p>`;
    if (stick || near) box.scrollTop = box.scrollHeight;
  }

  function renderChat() {
    const th = get(selId), card = $('#msgCard');
    card.classList.toggle('show-chat', !!th && mobile.matches);
    if (!th) { $('#chat').innerHTML = `<p class="chat-empty">${t('msg_none')}</p>`; return; }
    const hasPhone = !!(th.wa && th.wa.phone);
    const closed = !!(th.wa && th.wa.linked && !th.wa.open);      // WhatsApp: free text only within 24 h of the buyer's last reply
    const off = th.system || closed, canAct = !th.system && th.invoice;
    $('#chat').innerHTML = `
      <header class="chat-head">
        <button class="icon-btn back" id="back" aria-label="Back">${SVG.back}</button>
        ${avatar(th, 'sm')}
        <div class="who-c"><b>${esc(th.name)}${th.sample ? `<span class="tag-s">${t('msg_sample')}</span>` : ''}</b>${sub(th)}${chip(th)}</div>
        ${canAct || hasPhone ? `<button class="icon-btn" id="more" aria-haspopup="true" aria-expanded="false" aria-label="${esc(t('msg_more'))}">${SVG.more}</button>
        <div class="menu" id="menu" hidden>${canAct ? `<button data-act="remind">${t('msg_menu_remind')}</button><button data-act="invoice">${t('msg_menu_invoice')}</button>` : ''}${hasPhone ? `<button data-act="wa">${t('msg_menu_wa')}</button>` : ''}</div>` : ''}
      </header>
      <div class="chat-body" id="chatBody"></div>
      ${banner(th)}
      <div class="composer ${off ? 'off' : ''}" id="composer">
        <button class="tool" id="attach" aria-label="${esc(t('msg_attach'))}" title="${esc(t('msg_attach'))}" ${off ? 'disabled' : ''}>${SVG.clip}</button>
        <input type="file" id="file" hidden>
        <input type="text" id="msgInput" maxlength="1000" autocomplete="off" placeholder="${esc(th.system ? t('msg_ph_sys') : closed ? t('wa_ph_closed') : t('msg_ph', { name: th.name }))}" value="${esc(draft)}" ${off ? 'disabled' : ''}>
        <button class="tool" id="emoji" aria-label="${esc(t('msg_emoji'))}" title="${esc(t('msg_emoji'))}" ${off ? 'disabled' : ''}>${SVG.smile}</button>
        <button class="send" id="send" aria-label="${esc(t('msg_send'))}" ${draft.trim() && !off ? '' : 'disabled'}>${SVG.send}</button>
      </div>`;
    renderBody(true);
  }

  function render() { draft = $('#msgInput') ? $('#msgInput').value : draft; renderList(); renderChat(); }
  onRender(render);

  // ---------- actions ----------
  async function open(id) {
    selId = id; draft = '';
    const th = get(id);
    if (th && th.unread) { th.unread = 0; api('/api/messages/read', { method: 'POST', body: { thread: id } }).catch(() => {}); }
    renderList(); renderChat();
    if (!mobile.matches && $('#msgInput') && !$('#msgInput').disabled) $('#msgInput').focus();
  }

  function put(updated) { const i = threads.findIndex((x) => x.id === updated.id); if (i >= 0) threads[i] = updated; sortThreads(); }
  const sortThreads = () => threads.sort((a, b) => (!a.last - !b.last) || (a.last && b.last ? (a.last.at < b.last.at ? 1 : -1) : 0) || a.name.localeCompare(b.name));

  async function send() {
    const th = get(selId), v = $('#msgInput').value.trim();
    if (!th || !v || busy) return;
    busy = true; $('#send').disabled = true;
    try { const r = await api('/api/messages/send', { method: 'POST', body: { thread: th.id, text: v } }); draft = ''; $('#msgInput').value = ''; put(r.thread); renderList(); renderBody(true); }
    catch (e) { toast(waErr(e)); if (e.code === 'window_closed') load(th.id); }
    busy = false; $('#send').disabled = !$('#msgInput').value.trim();
    $('#msgInput').focus();
  }

  async function sendFile(file) {
    const th = get(selId);
    if (!th || !file) return;
    if (file.size > MAX_FILE) return toast(t('msg_big'));
    const form = new FormData(); form.append('thread', th.id); form.append('file', file, file.name);
    try { const r = await api('/api/messages/file', { method: 'POST', form }); put(r.thread); renderList(); renderBody(true); }
    catch (e) { toast(e.code === 'too_big' ? t('msg_big') : waErr(e)); if (e.code === 'window_closed') load(th.id); }
  }

  async function remind() {
    const th = get(selId);
    if (!th || !th.invoice) return;
    try {
      const r = await api('/api/invoices/remind', { method: 'POST', body: { id: th.invoice, lang: I18N.lang } });
      await load(r.thread);
      toast(r.via === 'whatsapp' ? t('wa_reminded', { buyer: r.buyer }) : r.via === 'demo' ? t('wa_reminded_demo', { buyer: r.buyer }) : r.via === 'no_phone' ? t('wa_reminded_nophone', { buyer: r.buyer }) : t('msg_reminded', { buyer: r.buyer }));
    } catch (e) { toast(e.code === 'paused' ? t('rem_paused') : e.code === 'no_channel' ? t('rem_nochan') : waErr(e)); }
  }

  // Opens the supplier's OWN WhatsApp with the message already typed (wa.me link). It works today for any number, with no Meta
  // account. The supplier presses Send in WhatsApp; Dues Desk cannot see ticks or replies for messages sent this way.
  function openWa() {
    const th = get(selId);
    if (!th || !th.wa || !th.wa.phone) return toast(t('wa_err_no_phone'));
    const typed = ($('#msgInput') && $('#msgInput').value.trim()) || '';
    const last = [...th.messages].reverse().find((m) => m.from === 'me' && m.text);
    const body = typed || (last ? last.text : '');
    window.open(`https://wa.me/${th.wa.phone.replace(/\D/g, '')}${body ? '?text=' + encodeURIComponent(body) : ''}`, '_blank', 'noopener');
  }

  // ---------- events ----------
  $('#chats').addEventListener('click', (e) => { const r = e.target.closest('[data-id]'); if (r) open(r.dataset.id); });
  $('#q').addEventListener('input', (e) => { q = e.target.value; renderList(); });
  $('#fAll').onclick = () => { filter = 'all'; renderList(); };
  $('#fUnread').onclick = () => { filter = 'unread'; renderList(); };

  const chat = $('#chat');
  chat.addEventListener('click', (e) => {
    const th = get(selId);
    if (e.target.closest('#back')) { selId = null; renderList(); renderChat(); return; }
    if (e.target.closest('#more')) { const m = $('#menu'); m.hidden = !m.hidden; $('#more').setAttribute('aria-expanded', !m.hidden); return; }
    const act = e.target.closest('[data-act]');
    if (act) { if ($('#menu')) $('#menu').hidden = true; if (act.dataset.act === 'remind') remind(); else if (act.dataset.act === 'wa') openWa(); else if (th && th.invoice) location.href = '/invoices?id=' + encodeURIComponent(th.invoice); return; }
    if (e.target.closest('#send')) send();
    else if (e.target.closest('#attach')) $('#file').click();
    else if (e.target.closest('#emoji')) {
      const old = $('#emojiPop');
      if (old) return old.remove();
      $('#composer').insertAdjacentHTML('beforeend', `<div class="emoji-pop" id="emojiPop">${EMOJI.map((x) => `<button type="button" data-e="${x}">${x}</button>`).join('')}</div>`);
    } else if (e.target.closest('[data-e]')) {
      const inp = $('#msgInput'), at = inp.selectionStart ?? inp.value.length, add = e.target.closest('[data-e]').dataset.e;
      inp.value = inp.value.slice(0, at) + add + inp.value.slice(inp.selectionEnd ?? at); inp.focus(); inp.setSelectionRange(at + add.length, at + add.length);
      draft = inp.value; $('#send').disabled = !draft.trim();
    }
  });
  chat.addEventListener('input', (e) => { if (e.target.id === 'msgInput') { draft = e.target.value; $('#send').disabled = !draft.trim(); } });
  chat.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.id === 'msgInput' && !e.isComposing) { e.preventDefault(); send(); } });
  chat.addEventListener('change', (e) => { if (e.target.id === 'file') { sendFile(e.target.files[0]); e.target.value = ''; } });
  document.addEventListener('click', (e) => {
    if ($('#emojiPop') && !e.target.closest('#emojiPop') && !e.target.closest('#emoji')) $('#emojiPop').remove();
    if ($('#menu') && !e.target.closest('#menu') && !e.target.closest('#more')) $('#menu').hidden = true;
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { $('#emojiPop')?.remove(); if ($('#menu')) $('#menu').hidden = true; } });

  // ---------- loading ----------
  async function load(keep) {
    try {
      const r = await api('/api/messages'), before = get(selId), unreadBefore = new Map(threads.map((x) => [x.id, x.unread]));
      threads = r.threads; sortThreads();
      if (keep) selId = keep;
      const now = get(selId);
      if (selId && !now) selId = null;
      if (loaded) {   // a buyer wrote back while you look at another chat
        for (const x of threads) if (!x.system && x.id !== selId && x.unread > (unreadBefore.get(x.id) ?? 0)) toast(t('wa_new_reply', { name: x.name }), { label: t('wa_view'), fn: () => open(x.id) });
      }
      loaded = true;
      const same = now && before && before.id === now.id;
      const fresh = now && (!before || sig(before) !== sig(now));                      // new message or a tick moved
      const headChanged = same && JSON.stringify(before.wa) !== JSON.stringify(now.wa);   // the 24-hour window opened or closed
      renderList();
      if (headChanged) { if (now.unread) { now.unread = 0; api('/api/messages/read', { method: 'POST', body: { thread: now.id } }).catch(() => {}); renderList(); } renderChat(); }
      else if (fresh && $('#chatBody') && same) { if (now.unread) { now.unread = 0; api('/api/messages/read', { method: 'POST', body: { thread: now.id } }).catch(() => {}); renderList(); } renderBody(false); }
      else if (!before || before.id !== selId || keep) renderChat();
    } catch { toast(t('err')); }
  }

  (async () => {
    applyStatic(); render();
    await load();
    const want = new URLSearchParams(location.search).get('thread');
    if (want && get(want)) open(want);
    else if (!mobile.matches && threads.length) open((threads.find((x) => x.unread && !x.system) || threads[0]).id);
    else render();
  })();

  // real time: a tiny request every 3 seconds; the full chat list is fetched only when the number it returns has moved
  async function pulse() {
    if (document.hidden) return;
    try { const p = await api('/api/messages/pulse'); if (ver !== null && p.v !== ver) await load(); ver = p.v; } catch { /* offline: try again in 3 s */ }
  }
  setInterval(pulse, 3000);
  setInterval(() => { if (!document.hidden) load(); }, 30000);   // safety net: a new buyer chat from another page
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { load(); pulse(); } });
})();
