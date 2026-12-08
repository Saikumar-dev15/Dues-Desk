// Manage page: where buyers pay you (UPI id, bank accounts), the reminder switches, your monthly collection target and the reminder channels.
// Everything is saved with /api/settings/*. Pause / the switches really change what the Invoices and Messages pages do.
(() => {
  'use strict';
  const { t, $, esc, api, inr, toast, I, onRender, applyStatic } = Shell;

  const SVG = {
    snow: '<svg viewBox="0 0 24 24"><path d="M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9"/></svg>',
    play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>',
    eye: '<svg viewBox="0 0 24 24"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/></svg>',
    eyeOff: '<svg viewBox="0 0 24 24"><path d="M3 3l18 18M10.6 6a9 9 0 0 1 1.4-.1c6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-3 3.7M6.6 7.3C4 9 2.5 12 2.5 12S6 18.5 12 18.5c1.5 0 2.8-.4 4-.9"/></svg>',
    copy: '<svg viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>',
    flip: '<svg viewBox="0 0 24 24"><path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5"/></svg>',
    plus: I.plus,
    bell: I.bell,
    link: '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
    wand: '<svg viewBox="0 0 24 24"><path d="M5 19 17 7M14 4v3M19 9h-3M6 5v2M7 6H5M18 16v2M19 17h-2"/></svg>',
    wa: '<svg viewBox="0 0 24 24"><path d="M4 20l1.3-4.2A8 8 0 1 1 8.4 19z"/></svg>',
    sms: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="12" rx="3"/><path d="M8 21l3-4M8 10h8M8 13h5"/></svg>',
    phone: '<svg viewBox="0 0 24 24"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/></svg>',
    mail: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m4 7 8 6 8-6"/></svg>',
    chat: '<svg viewBox="0 0 24 24"><path d="M4 5h16v11H9l-5 4z"/></svg>',
  };
  const CONTROLS = [['remindDue', SVG.bell], ['includeUpi', SVG.link], ['smartTone', SVG.wand]];
  const CHANNELS = [['whatsapp', SVG.wa], ['sms', SVG.sms], ['voice', SVG.phone], ['email', SVG.mail], ['chat', SVG.chat], ['alerts', I.bell]];

  let S = null, selBank = null, flipped = false, reveal = false;
  const full = {};   // account numbers fetched on demand (the list from the server only has the last 4 digits)

  const bank = () => (S.banks.find((b) => b.id === selBank) || S.banks.find((b) => b.primary) || S.banks[0] || null);
  const showFull = () => reveal || !S.safety.maskNumbers;
  const groups = (n) => n.replace(/(.{4})/g, '$1 ').trim();
  async function number(b) { if (!full[b.id]) full[b.id] = (await api(`/api/settings/bank/${encodeURIComponent(b.id)}/reveal`)).number; return full[b.id]; }

  // ---------- payment card ----------
  async function renderCards() {
    const b = bank(), n = S.banks.length;
    if (b && showFull() && !full[b.id]) { try { await number(b); } catch { /* shown masked */ } }
    const digits = !b ? '•••• •••• ••••' : showFull() && full[b.id] ? groups(full[b.id]) : '•••• •••• ' + b.last4;
    const chips = S.banks.map((x) => `<button class="pc-chip ${b && x.id === b.id ? 'sel' : ''}" data-bank="${x.id}"><i class="${x.primary ? 'pri' : ''}"></i>•• ${x.last4}</button>`).join('') + `<button class="pc-chip add" data-add aria-label="${esc(t('mg_new'))}">${SVG.plus}</button>`;
    const act = (k, ico, text, off) => `<button class="pc-act" data-act="${k}" ${off ? 'disabled' : ''}><span>${ico}</span>${text}</button>`;
    $('#cards').innerHTML = `
      <div class="card-head"><h2>${t('mg_cards')}</h2><span class="muted">${t('mg_accounts', { n })}</span></div>
      <div class="pc-stage"><div class="pc ${flipped ? 'flip' : ''} ${S.paused ? 'frozen' : ''}" id="pc" role="button" tabindex="0" aria-label="${esc(t('mg_tap'))}">
        <div class="pc-face front">
          <div class="pf-top"><span class="pf-pill">${t(S.paused ? 'mg_paused' : 'mg_active')}</span><span class="pf-logo">₹</span></div>
          <div class="pf-mid">${b ? `<b>${esc(b.bank)}</b><small>${esc(b.holder)}</small>` : `<b>${t('mg_none')}</b><small>${t('mg_none_sub')}</small>`}</div>
          <div class="pf-bot"><div><small>${t('mg_acc_no')}</small><b>${esc(digits)}</b></div><div><small>IFSC</small><b>${b ? esc(b.ifsc) : '••••••••'}</b></div></div>
        </div>
        <div class="pc-face back">
          <div class="pb-strip"></div>
          <div class="pb-body"><small>${t('pay_upi')}</small><b>${S.upi ? esc(S.upi) : t('mg_no_upi')}</b><small>${t('mg_upi_note')}</small></div>
        </div></div></div>
      <p class="tap-hint">${t('mg_tap')}</p>
      <div class="pc-chips">${chips}</div>
      <div class="pc-acts">${act('pause', S.paused ? SVG.play : SVG.snow, t(S.paused ? 'mg_resume' : 'mg_pause'))}${act('show', reveal ? SVG.eyeOff : SVG.eye, t(reveal ? 'mg_hide' : 'mg_show'), !b)}${act('copy', SVG.copy, t('mg_copy'), !b && !S.upi)}${act('flip', SVG.flip, t('mg_flip'))}</div>`;
  }

  // ---------- switches + target ----------
  const sw = (group, key, on) => `<button class="tgl" role="switch" aria-checked="${on}" data-g="${group || ''}" data-k="${key}"><i></i></button>`;

  function renderControls() {
    const pct = Math.min(100, Math.round(S.collectedMonth / S.target * 100));
    const max = Math.max(1000000, S.target);
    $('#controls').innerHTML = `
      <div class="card-head"><h2>${t('mg_controls')}</h2><span class="badge ${S.paused ? 'b-pending' : 'b-paid'}">${t(S.paused ? 'mg_paused' : 'mg_active')}</span></div>
      <div class="ctl-list">${CONTROLS.map(([k, ico]) => `<div class="ctl"><span class="ctl-ico">${ico}</span><span class="ctl-t"><b>${t('ctl_' + k)}</b><small>${t('ctl_' + k + '_d')}</small></span>${sw('controls', k, S.controls[k])}</div>`).join('')}</div>
      <div class="limit"><div class="limit-top"><span>${t('mg_target')}</span><b id="tgtVal">${inr(S.target)}</b></div>
        <input type="range" id="tgt" min="10000" max="${max}" step="5000" value="${S.target}" style="--p:${((S.target - 10000) / (max - 10000)) * 100}%" aria-label="${esc(t('mg_target'))}">
        <div class="range-ends"><span>${inr(10000)}</span><span>${inr(max)}</span></div>
        <div class="hatch"><i style="width:${pct}%"></i></div>
        <p class="limit-note"><b>${inr(S.collectedMonth)}</b> ${t('mg_collected')} · ${pct}%</p></div>`;
  }

  function renderChannels() {
    const on = Object.values(S.channels).filter(Boolean).length;
    $('#channels').innerHTML = `
      <div class="card-head"><h2>${t('mg_channels')}</h2><span class="muted">${t('mg_of', { n: on, total: CHANNELS.length })}</span></div>
      <p class="card-sub">${t('mg_channels_sub')}</p>
      <div class="chan-grid">${CHANNELS.map(([k, ico]) => `<div class="chan ${S.channels[k] ? 'on' : ''}"><span class="ctl-ico">${ico}</span><span class="ctl-t"><b>${t('ch_' + k)}</b><small>${t(S.live.includes(k) ? 'ch_live' : 'ch_setup')}</small></span>${sw('channels', k, S.channels[k])}</div>`).join('')}</div>`;
  }

  function render() { if (!S) return; renderCards(); renderControls(); renderChannels(); }
  onRender(render);

  // ---------- saving ----------
  async function save(body, undo) {
    try { S = await api('/api/settings/set', { method: 'POST', body }); Shell.setSettings(S); }
    catch { undo && undo(); toast(t('inv_err')); }
    render();
  }

  $('#cards').addEventListener('click', async (e) => {
    const chip = e.target.closest('[data-bank]'), act = e.target.closest('[data-act]');
    if (e.target.closest('[data-add]')) return Shell.openPayment((r) => { S = r; selBank = (r.banks[r.banks.length - 1] || {}).id; render(); });
    if (chip) { selBank = chip.dataset.bank; reveal = false; render(); return; }
    if (e.target.closest('#pc') && !act) { flipped = !flipped; $('#pc').classList.toggle('flip', flipped); return; }
    if (!act) return;
    const a = act.dataset.act, b = bank();
    if (a === 'flip') { flipped = !flipped; $('#pc').classList.toggle('flip', flipped); }
    else if (a === 'pause') save({ key: 'paused', value: !S.paused });
    else if (a === 'show') { reveal = !reveal; render(); }
    else if (a === 'copy') {
      try { await navigator.clipboard.writeText(b ? await number(b) : S.upi); toast(t(b ? 'mg_copied' : 'mg_copied_upi')); } catch { toast(t('inv_err')); }
    }
  });
  $('#cards').addEventListener('keydown', (e) => { if (e.target.id === 'pc' && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); flipped = !flipped; e.target.classList.toggle('flip', flipped); } });

  const flipSwitch = (e) => {
    const b = e.target.closest('.tgl'); if (!b) return;
    const g = b.dataset.g, k = b.dataset.k, was = g ? S[g][k] : S[k];
    if (g) S[g][k] = !was; render();   // shown at once, saved right after; undone if the server refuses
    save({ group: g || null, key: k, value: !was }, () => { S[g][k] = was; });
  };
  $('#controls').addEventListener('click', flipSwitch);
  $('#channels').addEventListener('click', flipSwitch);
  $('#controls').addEventListener('input', (e) => {
    if (e.target.id !== 'tgt') return;
    const v = +e.target.value; $('#tgtVal').textContent = inr(v);
    e.target.style.setProperty('--p', ((v - 10000) / (+e.target.max - 10000)) * 100 + '%');
  });
  $('#controls').addEventListener('change', (e) => { if (e.target.id === 'tgt') save({ key: 'target', value: +e.target.value }); });
  $('#newPay').onclick = () => Shell.openPayment((r) => { S = r; selBank = (r.banks[r.banks.length - 1] || {}).id; render(); });

  applyStatic();
  Shell.whenSettings.then((r) => { if (r) { S = r; render(); } else toast(t('err')); });
  document.addEventListener('visibilitychange', async () => { if (!document.hidden) { try { S = await api('/api/settings'); render(); } catch { /* keep what is shown */ } } });
})();
