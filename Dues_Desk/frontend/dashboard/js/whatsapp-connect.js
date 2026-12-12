// Connect WhatsApp page: paste your Meta keys once, press "Save and test", submit the reminder templates, see whether Meta can reach you.
// Backend: whatsapp.py (/api/whatsapp/config, /test, /templates). The keys are saved into .env and used at once, no restart needed.
// For safety the page only works on the computer that runs Dues Desk (http://localhost:5000).
(() => {
  'use strict';
  const { t, $, esc, toast, onRender, applyStatic } = Shell;
  let cfg = null, test = null, tpl = null, busy = false, publicUrl = '', draft = null;   // draft = what you typed but did not save yet

  async function call(path, opt = {}) {   // /api/whatsapp/* does not use the session id, so plain fetch
    const r = await fetch(path, { method: opt.method || 'GET', cache: 'no-store', headers: opt.body ? { 'Content-Type': 'application/json' } : undefined, body: opt.body ? JSON.stringify(opt.body) : undefined });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(j.error || r.status); e.code = j.error; e.detail = j.detail; throw e; }
    return j;
  }
  const stamp = (iso) => (iso ? new Intl.DateTimeFormat(I18N.lang === 'hi' ? 'hi-IN' : 'en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(iso)) : '');
  const live = () => cfg && cfg.mode === 'live';
  const has = (k) => I18N.t(k) !== k;
  const reasonText = (r, d) => (has('wc_why_' + r) ? t('wc_why_' + r) : t('wc_why_other', { detail: d || r }));

  function card1() {
    const pill = live() ? (test && test.ok ? ['ok', t('wc_pill_ok')] : test && !test.ok ? ['bad', t('wc_pill_bad')] : ['wait', t('wc_pill_saved')]) : cfg.mode === 'demo' ? ['wait', t('wc_pill_demo')] : ['', t('wc_pill_off')];
    const off = !cfg.local;
    let res = '';
    if (test && test.ok) res = `<div class="msg ok">${t('wc_ok', { number: esc(test.number || ''), name: esc(test.name || '-'), status: esc(test.nameStatus || '-'), quality: esc(test.quality || '-') })}</div>`;
    else if (test) res = `<div class="msg bad">${esc(reasonText(test.reason, test.detail))}</div>`;
    else if (cfg.mode === 'demo' && cfg.tokenSet) res = `<div class="msg warn">${t('wc_demo_keys')}</div>`;
    return `<section class="card ${off ? '' : ''}"><h2><span class="n">1</span>${t('wc_c1')}<span class="pill ${pill[0]}">${esc(pill[1])}</span></h2>
      <p class="sub">${t('wc_c1_sub')}</p>
      ${off ? `<div class="msg warn" style="margin-bottom:14px">${t('wc_localonly')}</div>` : ''}
      <form id="f1" novalidate class="${off ? 'dim' : ''}">
        <label>${t('wc_f_token')}<input class="inp" name="token" type="password" autocomplete="off" placeholder="${cfg.tokenSet ? '••••••••  ' + esc(t('wc_saved')) : 'EAAG…'}" value="${esc(draft ? draft.token : '')}"><small>${t('wc_f_token_h')}</small></label>
        <label>${t('wc_f_phone')}<input class="inp" name="phoneId" inputmode="numeric" autocomplete="off" value="${esc(draft ? draft.phoneId : cfg.phoneId)}"><small>${t('wc_f_phone_h')}</small></label>
        <label>${t('wc_f_waba')}<input class="inp" name="wabaId" inputmode="numeric" autocomplete="off" value="${esc(draft ? draft.wabaId : cfg.wabaId)}"><small>${t('wc_f_waba_h')}</small></label>
        <label>${t('wc_f_secret')}<input class="inp" name="secret" type="password" autocomplete="off" placeholder="${cfg.secretSet ? '••••••••  ' + esc(t('wc_saved')) : ''}" value="${esc(draft ? draft.secret : '')}"><small>${t('wc_f_secret_h')}</small></label>
        <div class="row"><button class="btn dark" type="submit" ${busy ? 'disabled' : ''}>${t('wc_save')}</button>
          <button class="btn light" type="button" id="demo">${t('wc_demo')}</button></div>
      </form>${res ? `<div style="margin-top:14px">${res}</div>` : ''}</section>`;
  }

  function card2() {
    const pillOf = (s) => (s === 'APPROVED' ? 'ok' : s === 'REJECTED' || s === 'DISABLED' || s === 'PAUSED' ? 'bad' : s === 'NOT_SUBMITTED' ? '' : 'wait');
    const rows = (tpl && tpl.templates) || [];
    const ok = rows.length && rows.every((r) => r.status === 'APPROVED');
    return `<section class="card ${live() ? '' : 'dim'}"><h2><span class="n">2</span>${t('wc_c2')}<span class="pill ${ok ? 'ok' : 'wait'}">${t(ok ? 'wc_all_ok' : 'wc_not_all')}</span></h2>
      <p class="sub">${t('wc_c2_sub')}</p>
      <table>${rows.map((r) => `<tr><td><code>${esc(r.name)}</code></td><td>${esc(r.language === 'hi' ? 'हिन्दी' : 'English')}</td><td><span class="pill ${pillOf(r.status)}" style="margin:0">${esc(has('wc_st_' + r.status) ? t('wc_st_' + r.status) : r.status)}</span></td></tr>`).join('')}</table>
      ${tpl && tpl.detail ? `<div class="msg bad" style="margin-top:12px">${esc(tpl.detail)}</div>` : ''}
      <div class="row" style="margin-top:14px"><button class="btn dark" id="subm" ${live() && cfg.local ? '' : 'disabled'}>${t('wc_submit')}</button><button class="btn light" id="refresh">${t('wc_refresh')}</button></div></section>`;
  }

  function card3() {
    const local = /^(localhost|127\.|\[::1\])/.test(location.hostname);
    const base = publicUrl || (local ? '' : location.origin);
    const url = base ? base.replace(/\/+$/, '') + cfg.webhookPath : '';
    return `<section class="card ${live() ? '' : 'dim'}"><h2><span class="n">3</span>${t('wc_c3')}<span class="pill ${cfg.lastWebhook ? 'ok' : cfg.lastVerify ? 'wait' : ''}">${cfg.lastWebhook ? t('wc_wh_ok') : cfg.lastVerify ? t('wc_wh_verified') : t('wc_wh_none')}</span></h2>
      <p class="sub">${t('wc_c3_sub')}</p>
      ${local && !publicUrl ? `<div class="msg warn" style="margin-bottom:14px">${t('wc_tunnel')}</div>` : ''}
      <form id="f3" class="row" style="margin-bottom:14px" novalidate><input class="inp" style="flex:1;min-width:220px" id="pub" placeholder="https://xxxx.ngrok-free.app" value="${esc(publicUrl)}"><button class="btn light" type="submit">${t('wc_show_url')}</button></form>
      <label style="display:grid;gap:5px;font-size:13px;font-weight:600;margin-bottom:12px">${t('wc_cb_url')}<span class="copy"><code>${esc(url || t('wc_cb_wait'))}</code>${url ? `<button class="btn light" data-copy="${esc(url)}">${t('wc_copy')}</button>` : ''}</span></label>
      <label style="display:grid;gap:5px;font-size:13px;font-weight:600">${t('wc_vt')}<span class="copy"><code>${esc(cfg.verifyToken || t('wc_vt_wait'))}</code>${cfg.verifyToken ? `<button class="btn light" data-copy="${esc(cfg.verifyToken)}">${t('wc_copy')}</button>` : ''}</span></label>
      <ol style="margin-top:16px"><li>${t('wc_w1')}</li><li>${t('wc_w2')}</li><li>${t('wc_w3')}</li></ol>
      <p class="sub" style="margin:14px 0 0">${cfg.lastVerify ? t('wc_last_verify', { time: esc(stamp(cfg.lastVerify)) }) : ''} ${cfg.lastWebhook ? t('wc_last_wh', { time: esc(stamp(cfg.lastWebhook)) }) : ''}</p></section>`;
  }

  function card4() {
    return `<section class="card ${live() ? '' : 'dim'}"><h2><span class="n">4</span>${t('wc_c4')}</h2>
      <ol style="margin-top:12px"><li>${t('wc_t1')}</li><li>${t('wc_t2')}</li><li>${t('wc_t3')}</li><li>${t('wc_t4')}</li></ol>
      <div class="row" style="margin-top:16px"><a class="btn dark" href="/contacts">${t('wc_go_contacts')}</a><a class="btn light" href="/messages">${t('wc_go_messages')}</a></div></section>`;
  }

  function render() {
    if (!cfg) return;
    if ($('#f1')) draft = Object.fromEntries(new FormData($('#f1')));
    const keep = document.activeElement && document.activeElement.name, hadPub = $('#pub') && document.activeElement === $('#pub');
    $('#wc').innerHTML = card1() + card2() + card3() + card4();
    if (keep && $(`#f1 [name=${keep}]`)) $(`#f1 [name=${keep}]`).focus();
    if (hadPub) $('#pub').focus();
  }
  onRender(render);

  async function runTest() { try { test = await call('/api/whatsapp/test'); } catch { test = { ok: false, reason: 'network' }; } }
  async function loadTemplates() { try { tpl = await call('/api/whatsapp/templates'); } catch { tpl = null; } }
  async function loadCfg() { try { cfg = await call('/api/whatsapp/config'); } catch { toast(t('err')); } }

  $('#wc').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (e.target.id === 'f3') { publicUrl = $('#pub').value.trim(); render(); return; }
    if (e.target.id !== 'f1' || busy) return;
    const f = Object.fromEntries(new FormData(e.target));
    busy = true; render();
    try {
      cfg = await call('/api/whatsapp/config', { method: 'POST', body: { token: f.token, phoneId: f.phoneId, wabaId: f.wabaId, secret: f.secret } });
      draft = null;
      await runTest(); await loadTemplates();
      toast(t(test.ok ? 'wc_connected' : 'wc_saved_bad'));
    } catch (x) { toast(t(x.code === 'local_only' ? 'wc_localonly' : 'wc_bad_input')); }
    busy = false; render();
  });
  $('#wc').addEventListener('click', async (e) => {
    const cp = e.target.closest('[data-copy]');
    if (cp) { try { await navigator.clipboard.writeText(cp.dataset.copy); toast(t('wc_copied')); } catch { /* clipboard blocked */ } return; }
    if (e.target.closest('#demo')) { try { cfg = await call('/api/whatsapp/config', { method: 'POST', body: { demo: true } }); test = null; await loadTemplates(); toast(t('wc_demo_on')); render(); } catch { toast(t('err')); } return; }
    if (e.target.closest('#refresh')) { await loadCfg(); await runTest(); await loadTemplates(); render(); return; }
    if (e.target.closest('#subm')) {
      e.target.closest('#subm').disabled = true;
      try { const r = await call('/api/whatsapp/templates', { method: 'POST' }); tpl = { ok: true, templates: r.templates }; const bad = r.results.filter((x) => x.result === 'failed'); toast(bad.length ? t('wc_submit_some_failed', { n: bad.length }) : t('wc_submitted')); if (bad.length) tpl.detail = bad[0].detail; }
      catch (x) { toast(t('wc_why_' + x.code) !== 'wc_why_' + x.code ? t('wc_why_' + x.code) : t('err')); }
      render();
    }
  });

  (async () => {
    applyStatic();
    await loadCfg(); if (!cfg) return;
    render();
    if (live()) { await runTest(); await loadTemplates(); render(); } else { await loadTemplates(); render(); }
  })();
  setInterval(async () => { if (!document.hidden && cfg && live()) { await loadCfg(); render(); } }, 10000);   // shows "Meta called your webhook" without a refresh
})();
