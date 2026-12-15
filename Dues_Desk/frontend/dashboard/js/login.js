// Phone + OTP sign-in page. Talks to /api/auth/otp/request, /api/auth/otp/verify and /api/auth/me (see db/auth.py).
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };
  I18N.lang = store.get('dd_lang');
  let phone = '', timer = null;

  const apply = () => {
    document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = I18N.t(el.dataset.i18n); });
    for (const l of I18N.codes) { const b = $('#' + l); if (b) { b.classList.toggle('on', l === I18N.lang); b.setAttribute('aria-pressed', l === I18N.lang); } }
    if (phone) $('#sentTo').textContent = I18N.t('login_sent', { phone: '+91 ' + phone });
    tick();
  };
  for (const l of I18N.codes) $('#' + l).onclick = () => { I18N.lang = l; store.set('dd_lang', l); apply(); };

  const err = (key, p) => { $('#err').textContent = key ? I18N.t(key, p) : ''; };
  const post = async (path, body) => {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    let j = {}; try { j = await r.json(); } catch { /* not JSON */ }
    return { ok: r.ok, status: r.status, j };
  };
  const digits = (s) => s.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '').replace(/^0(?=\d{10}$)/, '');

  // resend countdown
  let left = 0;
  function tick() {
    const b = $('#resend');
    b.disabled = left > 0;
    b.textContent = left > 0 ? I18N.t('login_resend_in', { n: left }) : I18N.t('login_resend');
  }
  function startTimer() { left = 30; tick(); clearInterval(timer); timer = setInterval(() => { left = Math.max(0, left - 1); tick(); if (!left) clearInterval(timer); }, 1000); }

  async function sendCode() {
    err('');
    const p = digits($('#phone').value);
    if (!/^[6-9]\d{9}$/.test(p)) return err('login_e_phone');
    $('#send').disabled = true;
    try {
      const { ok, status, j } = await post('/api/auth/otp/request', { phone: p });
      if (!ok) return err(status === 429 ? 'login_e_many' : j.error === 'sms_failed' || j.error === 'sms_not_configured' ? 'login_e_sms' : j.error === 'bad_phone' ? 'login_e_phone' : 'login_e_server');
      phone = p;
      $('#stepPhone').hidden = true; $('#stepCode').hidden = false;
      $('#sentTo').textContent = I18N.t('login_sent', { phone: '+91 ' + p });
      if (j.devCode) { const d = $('#dev'); d.hidden = false; d.textContent = 'Demo code: ' + j.devCode; }
      startTimer(); $('#code').focus();
    } catch { err('login_e_server'); } finally { $('#send').disabled = false; }
  }

  async function verify() {
    err('');
    const code = $('#code').value.replace(/\D/g, '');
    if (code.length !== 6) return err('login_e_code');
    $('#verify').disabled = true;
    try {
      const { ok, status, j } = await post('/api/auth/otp/verify', { phone, code, language: I18N.lang });
      if (!ok) {
        if (j.error === 'wrong_code') return err('login_e_wrong', { n: j.attemptsLeft ?? 0 });
        if (j.error === 'code_expired') return err('login_e_expired');
        return err(status === 429 ? 'login_e_many' : 'login_e_server');
      }
      // a returning user's saved language wins; a new user keeps the one they just picked
      if (!j.new && j.user && I18N.has(j.user.language)) store.set('dd_lang', j.user.language);
      location.href = new URLSearchParams(location.search).get('next') || '/';
    } catch { err('login_e_server'); } finally { $('#verify').disabled = false; }
  }

  $('#send').onclick = sendCode;
  $('#verify').onclick = verify;
  $('#phone').addEventListener('keydown', (e) => { if (e.key === 'Enter') sendCode(); });
  $('#code').addEventListener('keydown', (e) => { if (e.key === 'Enter') verify(); });
  $('#code').addEventListener('input', () => { if ($('#code').value.replace(/\D/g, '').length === 6) verify(); });
  $('#resend').onclick = () => { if (left === 0) { $('#stepCode').hidden = true; $('#stepPhone').hidden = false; sendCode(); } };
  $('#change').onclick = () => { $('#stepCode').hidden = true; $('#stepPhone').hidden = false; $('#dev').hidden = true; err(''); $('#phone').focus(); };

  // already logged in? go to the dashboard. In AUTH_MODE=required the demo link makes no sense, so hide it.
  fetch('/api/auth/me').then((r) => r.json()).then((j) => {
    if (j.user) location.replace('/');
    if (j.mode === 'required') $('#demo').hidden = true;
  }).catch(() => { /* server not reachable: the form will say so */ });
  apply();
})();
