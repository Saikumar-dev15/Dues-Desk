// Account page: profile, bank accounts / UPI, safety switches, this device, and what you have used of the app's limits.
// Data: /api/account and /api/settings/*. There is no login in Dues Desk yet, so "sessions" shows only this browser.
(() => {
  'use strict';
  const { t, $, esc, api, inr, loc, toast, I, av, onRender, applyStatic } = Shell;

  const SVG = {
    user: '<svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3.8"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/></svg>',
    shop: '<svg viewBox="0 0 24 24"><path d="M4 9l1.5-5h13L20 9M4 9v11h16V9M4 9c0 1.7 1.3 3 3 3s3-1.3 3-3c0 1.7 1.3 3 3 3s3-1.3 3-3c0 1.7 1.3 3 3 3"/></svg>',
    mail: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m4 7 8 6 8-6"/></svg>',
    phone: '<svg viewBox="0 0 24 24"><rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/></svg>',
    pin: '<svg viewBox="0 0 24 24"><path d="M12 21s7-6 7-11.5A7 7 0 0 0 5 9.5C5 15 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>',
    edit: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4"/></svg>',
    bank: '<svg viewBox="0 0 24 24"><path d="M3 9.5 12 4l9 5.5M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18"/></svg>',
    upi: '<svg viewBox="0 0 24 24"><path d="M5 18 11 6l3 6 5-8M4 21h16"/></svg>',
    trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10 11v5M14 11v5"/></svg>',
    check: '<svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
    star: '<svg viewBox="0 0 24 24"><path d="m12 3.5 2.7 5.6 6.1.8-4.5 4.2 1.1 6-5.4-3-5.4 3 1.1-6L3.2 9.9l6.1-.8z"/></svg>',
    shield: '<svg viewBox="0 0 24 24"><path d="M12 3 5 6v5.5c0 4.5 3 8 7 9.5 4-1.5 7-5 7-9.5V6z"/><path d="m9 12 2.2 2.2L15.5 10"/></svg>',
    eye: '<svg viewBox="0 0 24 24"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/></svg>',
    bell: I.bell,
    laptop: '<svg viewBox="0 0 24 24"><rect x="4.5" y="5" width="15" height="10.5" rx="2"/><path d="M2.5 19h19"/></svg>',
  };
  const SAFETY = [['confirmPaid', SVG.shield], ['confirmRemind', SVG.bell], ['maskNumbers', SVG.eye]];

  let A = null;
  const day = (iso, o = { day: 'numeric', month: 'short', year: 'numeric' }) => new Intl.DateTimeFormat(loc(), o).format(new Date(iso));

  function renderProfile() {
    const S = A.settings, p = S.profile, name = p.name || p.shop || t('profile_name');
    const w = name.trim().split(/\s+/), ini = ((w[0]?.[0] || '') + (w[1]?.[0] || '')).toUpperCase();
    const tile = (ico, label, v) => `<div class="info"><span class="info-ico">${ico}</span><span><small>${label}</small><b class="${v ? '' : 'muted'}">${v ? esc(v) : '—'}</b></span></div>`;
    $('#profile').innerHTML = `
      <div class="pr-top"><span class="pr-av" aria-hidden="true">${esc(ini || 'MS')}<i class="pr-badge">${SVG.star}</i></span>
        <div class="pr-id"><h2>${esc(name)}</h2><p>${esc(p.email || t('acc_no_email'))}</p>
          <div class="tags"><span class="tg t-orange">${SVG.star}${t('tier_' + A.tier)} ${t('prog_member')}</span><span class="tg">${t('acc_since', { date: day(A.since, { month: 'short', year: 'numeric' }) })}</span></div></div>
        <button class="btn outline sm" id="editProfile">${SVG.edit}${t('acc_edit')}</button></div>
      <div class="info-grid">${tile(SVG.user, t('acc_name'), p.name)}${tile(SVG.shop, t('acc_shop'), p.shop)}${tile(SVG.mail, t('acc_email'), p.email)}${tile(SVG.phone, t('acc_phone'), p.phone)}${tile(SVG.pin, t('acc_loc'), p.location)}</div>`;
  }

  function renderBanks() {
    const S = A.settings;
    const row = (ico, tint, name, sub, right) => `<div class="bk"><span class="bk-ico" style="--tint:${tint}">${ico}</span><span class="bk-t"><b>${esc(name)}</b><small>${esc(sub)}</small></span><span class="bk-r">${right}</span></div>`;
    const tints = ['#4E7BFF', '#2BB38A', '#E8A33A', '#B16CEA', '#F4637A', '#38BDF8'];
    $('#banks').innerHTML = `
      <div class="card-head"><h2>${t('acc_banks')}</h2><button class="btn outline sm" id="addBank">${I.plus}${t('acc_link')}</button></div>
      <div class="bk-list">
        ${row(SVG.upi, '#E8532A', t('pay_upi'), S.upi || t('mg_no_upi'), `<button class="chip-btn" id="editUpi">${t(S.upi ? 'acc_edit_short' : 'pay_add')}</button>`)}
        ${S.banks.map((b, i) => row(SVG.bank, tints[i % tints.length], b.bank, `${b.holder} · •••• ${b.last4}`,
          b.primary ? `<span class="tg t-orange">${t('acc_primary')}</span>` : `<button class="chip-btn" data-primary="${b.id}">${t('acc_make')}</button><button class="icon-x" data-del="${b.id}" aria-label="${esc(t('cal_delete'))}">${SVG.trash}</button>`)).join('')}
      </div>${S.banks.length ? '' : `<p class="empty-note">${t('acc_no_banks')}</p>`}`;
  }

  function renderSafety() {
    const S = A.settings, on = SAFETY.filter(([k]) => S.safety[k]).length;
    $('#safety').innerHTML = `
      <div class="card-head"><h2>${t('acc_safety')}</h2><span class="badge b-paid">${t('acc_n_on', { n: on })}</span></div>
      <div class="ctl-list">${SAFETY.map(([k, ico]) => `<div class="ctl"><span class="ctl-ico">${ico}</span><span class="ctl-t"><b>${t('safe_' + k)}</b><small>${t('safe_' + k + '_d')}</small></span>
        <button class="tgl" role="switch" aria-checked="${S.safety[k]}" data-k="${k}"><i></i></button></div>`).join('')}</div>
      <h4 class="kicker">${t('acc_sessions')}</h4>
      <div class="ctl"><span class="ctl-ico">${SVG.laptop}</span><span class="ctl-t"><b>${esc(A.device.browser)}${A.device.system ? ' · ' + esc(A.device.system) : ''}</b><small>${t('acc_now')}</small></span><span class="tg t-green">${t('acc_this')}</span></div>
      <p class="card-sub">${t('acc_nologin')}</p>`;
  }

  function renderUsage() {
    const u = A.usage, mb = (n) => (n / 1e6).toFixed(1) + ' MB';
    const bar = (label, used, max, text) => `<div class="use"><div class="use-top"><span>${label}</span><b>${text}</b></div><div class="hatch"><i style="width:${Math.min(100, used / max * 100)}%"></i></div></div>`;
    $('#usage').innerHTML = `
      <div class="card-head"><h2>${t('acc_usage')}</h2><span class="muted">${t('acc_resets')}</span></div>
      ${bar(t('use_events'), u.events.used, u.events.max, `${u.events.used} / ${u.events.max}`)}
      ${bar(t('use_files'), u.files.used, u.files.max, `${u.files.used} / ${u.files.max}`)}
      ${bar(t('use_bytes'), u.bytes.used, u.bytes.max, `${mb(u.bytes.used)} / ${mb(u.bytes.max)}`)}
      <p class="card-sub">${t('acc_usage_note')}</p>`;
  }

  function render() { if (!A) return; renderProfile(); renderBanks(); renderSafety(); renderUsage(); }
  onRender(render);

  // ---------- profile dialog ----------
  function editProfile() {
    const p = A.settings.profile, m = $('#modal');
    const f = (k, label, extra = '') => `<label>${label}<input class="inp" name="${k}" maxlength="80" autocomplete="off" value="${esc(p[k])}" ${extra}></label>`;
    m.innerHTML = `<form class="modal-card" id="pForm" novalidate><h3 id="pTitle">${t('acc_edit_title')}</h3>
      ${f('name', t('acc_name'))}${f('shop', t('acc_shop'))}${f('email', t('acc_email'), 'inputmode="email"')}${f('phone', t('acc_phone'), 'inputmode="tel"')}${f('location', t('acc_loc'))}
      <p class="err" id="pErr" hidden></p><div class="modal-actions"><button type="button" class="btn outline" id="pCancel">${t('inv_cancel')}</button><button class="btn dark" type="submit">${t('pm_save')}</button></div></form>`;
    m.hidden = false; m.querySelector('[name=name]').focus();
  }
  const closeModal = () => { $('#modal').hidden = true; $('#modal').innerHTML = ''; };
  $('#modal').addEventListener('click', (e) => { if (e.target === $('#modal') || e.target.closest('#pCancel')) closeModal(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#modal').hidden) closeModal(); });
  $('#modal').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = e.target.querySelector('[type=submit]'); btn.disabled = true;
    try { const r = await api('/api/settings/profile', { method: 'POST', body: Object.fromEntries(new FormData(e.target)) }); A.settings = r; Shell.setSettings(r); closeModal(); render(); toast(t('pm_saved')); }
    catch (x) { $('#pErr').textContent = t(x.status === 400 ? 'acc_bad' : 'inv_err'); $('#pErr').hidden = false; btn.disabled = false; }
  });

  // ---------- actions ----------
  const afterPay = (r) => { A.settings = r; render(); };
  $('#profile').addEventListener('click', (e) => { if (e.target.closest('#editProfile')) editProfile(); });
  $('#banks').addEventListener('click', async (e) => {
    const pri = e.target.closest('[data-primary]'), del = e.target.closest('[data-del]');
    try {
      if (e.target.closest('#addBank') || e.target.closest('#editUpi')) Shell.openPayment(afterPay);
      else if (pri) { A.settings = await api('/api/settings/bank/primary', { method: 'POST', body: { id: pri.dataset.primary } }); Shell.setSettings(A.settings); render(); }
      else if (del && confirm(t('acc_del_ask'))) { A.settings = await api(`/api/settings/bank/${encodeURIComponent(del.dataset.del)}`, { method: 'DELETE' }); Shell.setSettings(A.settings); render(); }
    } catch { toast(t('inv_err')); }
  });
  $('#safety').addEventListener('click', async (e) => {
    const b = e.target.closest('.tgl'); if (!b) return;
    const k = b.dataset.k, was = A.settings.safety[k];
    A.settings.safety[k] = !was; renderSafety();
    try { A.settings = await api('/api/settings/set', { method: 'POST', body: { group: 'safety', key: k, value: !was } }); Shell.setSettings(A.settings); }
    catch { A.settings.safety[k] = was; toast(t('inv_err')); }
    renderSafety();
  });

  async function load() { try { A = await api('/api/account'); Shell.setSettings(A.settings); render(); } catch { toast(t('err')); } }
  applyStatic(); load();
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
