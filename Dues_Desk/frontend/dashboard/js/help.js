// Help Center: search, six problem categories, an accordion of problems with their fix, and a live "Setup check".
// The articles are in help-data.js (window.HELP).
(() => {
  'use strict';
  const { t, $, esc, api, I, store, onRender, applyStatic, toast } = Shell;
  const H = window.HELP;

  const CAT_ICON = { voice: I.voice, dues: I.invoices, remind: I.bell, pay: I.payments, account: I.settings, more: I.calendar };
  const POPULAR = [['mic', 'माइक'], ['paid', 'paid'], ['reminder', 'reminder'], ['UPI', 'UPI'], ['restart', 'restart']];
  const FEATURED = ['v_mic', 'd_gone', 'r_notreceived', 'd_wrongpaid', 'a_motion', 'a_server'];   // the "Frequently asked" list before anyone searches
  const PLUS = '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>';
  const CLOSE = '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>';

  const L = () => (I18N.lang === 'hi' ? 'hi' : 'en');   // help articles exist in Hindi and English; Telugu / Tamil / Kannada readers get English until they are translated
  const txt = (a) => a[L()];
  let cat = null, q = '', openId = null, showAll = false, results = null, checking = false;

  // ---------- search + filter ----------
  const hay = (a) => `${a.en.q} ${a.hi.q} ${a.en.p} ${a.hi.p} ${a.en.steps.join(' ')} ${a.hi.steps.join(' ')} ${a.kw || ''}`.toLowerCase();
  const matches = (a) => q.trim().toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay(a).includes(w));

  function visible() {
    if (q.trim()) return H.articles.filter((a) => (!cat || a.cat === cat) && matches(a));
    if (cat) return H.articles.filter((a) => a.cat === cat);
    return showAll ? H.articles : FEATURED.map((id) => H.articles.find((a) => a.id === id)).filter(Boolean);
  }

  // ---------- pieces ----------
  function renderPopular() {
    $('#hpPop').innerHTML = `<span>${t('hp_popular')}</span>` + POPULAR.map(([en, hi]) => { const w = L() === 'en' ? en : hi; return `<button data-q="${esc(w)}">${esc(w)}</button>`; }).join('');
  }

  function renderCats() {
    $('#hpCats').innerHTML = H.cats.map((c, i) => {
      const n = H.articles.filter((a) => a.cat === c.id).length, x = txt(c);
      return `<button class="hp-cat enter" style="--i:${i}" data-cat="${c.id}" aria-pressed="${cat === c.id}"><span class="ci">${CAT_ICON[c.id]}</span><b>${esc(x.t)}</b><small>${esc(x.d)}</small><em>${t(n === 1 ? 'hp_articles_one' : 'hp_articles', { n })}</em></button>`;
    }).join('');
  }

  function body(a) {
    const x = txt(a);
    return `<div class="faq-a">${x.p ? `<p>${esc(x.p)}</p>` : ''}${x.steps && x.steps.length ? `<ol>${x.steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ol>` : ''}${x.note ? `<div class="hp-tip"><span>${esc(x.note)}</span></div>` : ''}${a.go ? `<a class="goto" href="${esc(a.go[0])}">${esc(a.go[L() === 'en' ? 1 : 2])} →</a>` : ''}</div>`;
  }

  function renderFaq() {
    const list = visible(), c = cat && H.cats.find((x) => x.id === cat);
    let title = t('hp_faq');
    if (q.trim()) title = t(list.length === 1 ? 'hp_results_one' : 'hp_results', { n: list.length, q: q.trim() });
    else if (c) title = txt(c).t; else if (showAll) title = t('hp_all');
    const clear = q.trim() || cat || showAll ? `<button class="hp-clear" id="hpClear">${t('hp_clear')}</button>` : '';
    $('#hpFaq').innerHTML = `<div class="hp-head"><h3>${esc(title)}</h3>${clear}</div>`
      + (list.length ? `<div class="faq">${list.map((a) => `<div class="faq-i ${a.id === openId ? 'open' : ''}"><button class="faq-q" data-a="${a.id}" aria-expanded="${a.id === openId}"><span>${esc(txt(a).q)}</span><span class="pm">${a.id === openId ? CLOSE : PLUS}</span></button>${a.id === openId ? body(a) : ''}</div>`).join('')}</div>`
        : `<p class="faq-none">${t('hp_none')}</p>`)
      + (!q.trim() && !cat && !showAll ? `<p style="text-align:center;margin:14px 0 0"><button class="btn light" id="hpMore">${t('hp_all')} (${H.articles.length})</button></p>` : '');
  }

  // ---------- setup check ----------
  async function runCheck() {
    checking = true; renderStuck();
    const rows = [];
    let contacts = null;
    try { const c = await (await fetch('/api/config', { cache: 'no-store' })).json(); rows.push(['server', 'ok', t('ck_ok')]); rows.push(['voice', c.sarvam ? 'ok' : 'warn', t(c.sarvam ? 'ck_sarvam' : 'ck_browser'), c.sarvam ? '' : t('ck_fix_voice')]); }
    catch { rows.push(['server', 'bad', t('ck_bad'), t('ck_fix_server')]); }
    try { contacts = await api('/api/contacts'); } catch { /* server problem is already shown above */ }
    let mic = 'ck_unknown', micState = 'warn';
    try { const r = await navigator.permissions.query({ name: 'microphone' }); mic = { granted: 'ck_granted', denied: 'ck_denied', prompt: 'ck_prompt' }[r.state] || 'ck_unknown'; micState = { granted: 'ok', denied: 'bad', prompt: 'warn' }[r.state] || 'warn'; } catch { /* Firefox / Safari do not tell */ }
    rows.push(['mic', micState, t(mic), micState === 'bad' ? t('ck_fix_mic') : '']);
    const n = 'Notification' in window ? Notification.permission : 'default';
    rows.push(['notif', n === 'granted' ? 'ok' : n === 'denied' ? 'bad' : 'warn', t({ granted: 'ck_granted', denied: 'ck_denied', default: 'ck_prompt' }[n]), n === 'granted' ? '' : t('ck_fix_notif')]);
    rows.push(['secure', window.isSecureContext ? 'ok' : 'bad', t(window.isSecureContext ? 'ck_yes' : 'ck_no'), window.isSecureContext ? '' : t('ck_fix_secure')]);
    let ls = true; try { localStorage.setItem('dd_t', '1'); localStorage.removeItem('dd_t'); } catch { ls = false; }
    rows.push(['store', ls ? 'ok' : 'bad', t(ls ? 'ck_working' : 'ck_blocked'), ls ? '' : t('ck_fix_store')]);
    if (contacts) rows.push(['data', 'ok', t('ck_data_v', { d: contacts.contacts.reduce((s, c) => s + c.dues, 0), c: contacts.contacts.length })]);
    results = rows; checking = false; renderStuck();
  }

  function details() {
    const lines = [`Dues Desk help details`, `Time: ${new Date().toString()}`, `Browser: ${navigator.userAgent}`, `Language: ${I18N.lang}`, `Theme: ${document.documentElement.dataset.theme}, accent ${DDPrefs.accent()}, reduce motion ${DDPrefs.motionOff()}`, `Page: ${location.href}`, `Session id: …${String(Shell.sid).slice(-6)}`];
    (results || []).forEach((r) => lines.push(`${r[0]}: ${r[1]} (${r[2]})`));
    return lines.join('\n');
  }

  function renderStuck() {
    const label = (k) => t({ server: 'ck_server', voice: 'ck_voice', mic: 'ck_mic', notif: 'ck_notif', secure: 'ck_secure', store: 'ck_store', data: 'ck_data' }[k]);
    $('#hpStuck').innerHTML = `<h3>${t('hp_stuck')}</h3><p>${t('hp_stuck_d')}</p>
      <button class="st-row main" id="hpRun" ${checking ? 'disabled' : ''}><span class="ctl-ico">${I.check}</span><span><b>${t(results ? 'hp_check_again' : 'hp_check_run')}</b></span>${I.arrow.replace('<svg', '<svg class="go"')}</button>
      ${results ? `<div class="chk"><h4>${t('ck_title')}</h4>${results.map(([k, s, v, fix]) => `<div class="chk-r ${s}"><i></i><span>${label(k)}${fix ? `<span class="fix">${esc(fix)}</span>` : ''}</span><b>${esc(v)}</b></div>`).join('')}</div>` : ''}
      <a class="st-row" href="/?sage=1"><span class="ctl-ico">${I.voice}</span><span><b>${t('hp_voice')}</b><small>${t('hp_voice_d')}</small></span>${I.arrow.replace('<svg', '<svg class="go"')}</a>
      <a class="st-row" href="/messages?thread=dues-desk"><span class="ctl-ico">${I.messages}</span><span><b>${t('hp_notices')}</b><small>${t('hp_notices_d')}</small></span>${I.arrow.replace('<svg', '<svg class="go"')}</a>
      <button class="st-row" id="hpCopy"><span class="ctl-ico"><svg viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg></span><span><b>${t('hp_copy')}</b></span></button>`;
  }

  // ---------- events ----------
  $('#hpSearch').addEventListener('input', (e) => { q = e.target.value; openId = null; renderFaq(); });
  $('#hpPop').addEventListener('click', (e) => { const b = e.target.closest('[data-q]'); if (!b) return; q = b.dataset.q; $('#hpSearch').value = q; openId = null; renderFaq(); $('#hpFaq').scrollIntoView({ behavior: DDPrefs.motionOff() ? 'auto' : 'smooth', block: 'start' }); });
  $('#hpCats').addEventListener('click', (e) => { const b = e.target.closest('[data-cat]'); if (!b) return; cat = cat === b.dataset.cat ? null : b.dataset.cat; openId = null; renderCats(); renderFaq(); if (cat) $('#hpFaq').scrollIntoView({ behavior: DDPrefs.motionOff() ? 'auto' : 'smooth', block: 'start' }); });
  $('#hpFaq').addEventListener('click', (e) => {
    const a = e.target.closest('[data-a]');
    if (a) { openId = openId === a.dataset.a ? null : a.dataset.a; renderFaq(); return; }
    if (e.target.closest('#hpMore')) { showAll = true; renderFaq(); }
    if (e.target.closest('#hpClear')) { q = ''; cat = null; showAll = false; openId = null; $('#hpSearch').value = ''; renderCats(); renderFaq(); }
  });
  $('#hpStuck').addEventListener('click', async (e) => {
    if (e.target.closest('#hpRun')) runCheck();
    else if (e.target.closest('#hpCopy')) {
      try { await navigator.clipboard.writeText(details()); toast(t('hp_copied')); } catch { toast(t('inv_err')); }
    }
  });

  function render() { renderPopular(); renderCats(); renderFaq(); renderStuck(); }
  onRender(render);
  applyStatic(); render();
  const deep = location.hash.slice(1); if (deep && H.articles.some((a) => a.id === deep)) { openId = deep; showAll = true; render(); }
})();
