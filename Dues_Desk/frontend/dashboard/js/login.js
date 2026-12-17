// Sign in, sign up and password reset for Dues Desk. Talks to /api/auth/* (db/auth.py, db/social.py).
// The mobile number is the main way in. Username + password is the second way. A code to the registered mobile is the
// fallback when the password is forgotten or typed wrong.
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
    del: (k) => { try { localStorage.removeItem(k); } catch { /* private mode */ } },
  };
  const ACCOUNTS = 'dd_accounts';          // the last few accounts used on THIS device: id (mobile or username) + name. No passwords.
  const USER_RE = /^[A-Za-z][A-Za-z0-9_.]{2,19}$/;
  I18N.lang = store.get('dd_lang');

  // ---------- small helpers ----------
  const digits = (s) => s.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '').replace(/^0(?=\d{10}$)/, '');
  const validPhone = (p) => /^[6-9]\d{9}$/.test(p);
  const codeOf = (p) => $('#' + p + '-input').value.replace(/\D/g, '');
  const ERR = {
    bad_phone: 'login_e_phone', bad_code: 'login_e_code', bad_identifier: 'au_e_ident', no_account: 'au_e_no_account',
    phone_taken: 'au_e_taken_phone', username_taken: 'au_e_taken_user', bad_username: 'au_e_username', bad_name: 'au_e_name',
    bad_shop: 'au_e_shop', weak_password: 'au_e_pw', must_agree: 'au_e_agree', code_expired: 'login_e_expired',
    reset_expired: 'au_e_reset_expired', account_disabled: 'au_e_disabled', no_phone_on_account: 'au_e_no_phone',
    too_many_requests: 'login_e_many', too_many_attempts: 'login_e_many', sms_failed: 'login_e_sms', sms_not_configured: 'login_e_sms',
    bad_credentials: 'au_e_bad', wrong_password: 'au_e_wrong_pw', wrong_code: 'login_e_wrong', guest_off: 'login_e_server',
  };

  // ---------- one place for every message, so a language change can redraw it ----------
  const errs = {};   // prefix -> [key, params] currently shown
  function showErr(p, key, params) {
    errs[p] = key ? [key, params] : null;
    const el = $('#' + p + '-err');
    if (el) el.textContent = key ? I18N.t(key, params || {}) : '';
  }
  function fail(p, status, j) {
    const key = status === 429 ? 'login_e_many' : (ERR[j.error] || 'login_e_server');
    showErr(p, key, { n: j.attemptsLeft ?? 0 });
  }

  // one request; a network failure shows a message instead of throwing
  async function call(p, path, body) {
    try {
      const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
      let j = {}; try { j = await r.json(); } catch { /* not JSON */ }
      return { ok: r.ok, status: r.status, j };
    } catch {
      showErr(p, 'login_e_server');
      return null;
    }
  }

  // ---------- the 6-digit code boxes (sign in, sign up, reset) ----------
  const pending = { in: '', up: '', fg: '' };   // the mobile number (in, up) or the username (fg) the code was sent for
  const sentTo = { in: '', up: '', fg: '' };    // masked number, to show again after a language change
  let left = 0, timer = null;
  function tick() {
    for (const p of ['in', 'up', 'fg']) {
      const b = $('#' + p + '-resend');
      if (!b) continue;
      b.disabled = left > 0;
      b.textContent = left > 0 ? I18N.t('login_resend_in', { n: left }) : I18N.t('login_resend');
    }
  }
  function countdown() {
    left = 30; tick(); clearInterval(timer);
    timer = setInterval(() => { left = Math.max(0, left - 1); tick(); if (!left) clearInterval(timer); }, 1000);
  }
  function showCode(p, masked, devCode) {
    sentTo[p] = masked;
    $('#' + p + '-code').hidden = false;
    if (p === 'fg') { $('#fg-ident').hidden = true; $('#fg-newpw').hidden = true; }
    $('#' + p + '-input').value = '';
    $('#' + p + '-sent').textContent = I18N.t('login_sent', { phone: masked });
    const dev = $('#dev');
    dev.hidden = !devCode; dev.textContent = devCode ? 'Demo code: ' + devCode : '';   // only when the server echoes codes (DEV_OTP_ECHO)
    $('#' + p + '-input').focus();
    countdown();
  }
  function hideCode(p) {
    pending[p] = '';
    const box = $('#' + p + '-code');
    if (box) box.hidden = true;
    if (p === 'fg') { $('#fg-ident').hidden = false; $('#fg-newpw').hidden = true; }
  }

  // ---------- sending codes ----------
  async function sendLogin(phone) {                       // sign in with a mobile code
    showErr('in', null);
    const r = await call('in', '/api/auth/otp/request', { phone, purpose: 'login' });
    if (!r) return;
    if (!r.ok) return fail('in', r.status, r.j);
    pending.in = phone; showCode('in', r.j.maskedPhone, r.j.devCode);
  }
  async function sendSignup(phone) {                      // sign up: prove the number is yours
    showErr('up', null);
    const r = await call('up', '/api/auth/otp/request', { phone, purpose: 'signup' });
    if (!r) return false;
    if (!r.ok) { fail('up', r.status, r.j); return false; }
    pending.up = phone; showCode('up', r.j.maskedPhone, r.j.devCode); renderButtons();
    return true;
  }
  async function sendReset(ident) {                       // forgot password: the code goes to the number on the account
    showErr('fg', null);
    const r = await call('fg', '/api/auth/password/forgot', { identifier: ident });
    if (!r) return;
    if (!r.ok) return fail('fg', r.status, r.j);
    pending.fg = ident; showCode('fg', r.j.maskedPhone, r.j.devCode);
  }

  // ---------- views ----------
  const VIEWS = { in: '#viewIn', up: '#viewUp', fg: '#viewFg' };
  function show(v) {
    for (const k of Object.keys(VIEWS)) $(VIEWS[k]).hidden = k !== v;
    const onUp = v === 'up';
    for (const [id, on] of [['#segIn', !onUp], ['#segUp', onUp]]) {
      $(id).classList.toggle('on', on); $(id).setAttribute('aria-selected', String(on));
    }
    window.scrollTo({ top: 0 });
  }
  let inMode = 'otp';
  function setTab(mode) {
    inMode = mode;
    const otp = mode === 'otp';
    $('#formOtp').hidden = !otp; $('#formPass').hidden = otp;
    $('#in-code').hidden = true; pending.in = '';
    for (const [id, on] of [['#tabOtp', otp], ['#tabPass', !otp]]) {
      $(id).classList.toggle('on', on); $(id).setAttribute('aria-selected', String(on));
    }
    hideOffer(); showErr('in', null);
    if (!otp) offerSaved();   // a click, so the browser may show its saved-login choice
  }

  // ---------- sign in with a mobile code ----------
  async function sendIn(e) {
    e.preventDefault(); showErr('in', null);
    const p = digits($('#phone').value);
    if (!validPhone(p)) return showErr('in', 'login_e_phone');
    await sendLogin(p);
  }
  async function verifyIn() {
    const code = codeOf('in');
    if (code.length !== 6) return showErr('in', 'login_e_code');
    const r = await call('in', '/api/auth/otp/verify', { phone: pending.in, code, purpose: 'login' });
    if (!r) return;
    if (!r.ok) return fail('in', r.status, r.j);
    remember(r.j.user); goHome();
  }

  // ---------- sign in with username / mobile + password ----------
  async function signIn(e) {
    e.preventDefault(); showErr('in', null); hideOffer();
    const identifier = $('#ident').value.trim(), password = $('#pw').value;
    if (!identifier) return showErr('in', 'au_e_ident');
    if (!password) return showErr('in', 'au_e_pw_empty');
    const r = await call('in', '/api/auth/signin', { identifier, password });
    if (!r) return;
    if (!r.ok) {
      fail('in', r.status, r.j);
      if (r.j.canUseOtp) showOffer(identifier);   // wrong or forgotten password: offer the code
      return;
    }
    saveCredential(identifier, password, r.j.user);
    remember(r.j.user); goHome();
  }
  function showOffer() { $('#in-offer').hidden = false; }
  function hideOffer() { $('#in-offer').hidden = true; }

  // ---------- forgot password: code -> new password (and optionally a new username) ----------
  let resetToken = '';
  function startForgot(ident) {
    show('fg'); hideCode('fg'); showErr('fg', null);
    $('#fg-ident').hidden = false; $('#fg-newpw').hidden = true;
    $('#fgIdent').value = ident || '';
    $('#fgIdent').focus();
  }
  async function fgSend(e) {
    e.preventDefault(); showErr('fg', null);
    const ident = $('#fgIdent').value.trim();
    if (!ident) return showErr('fg', 'au_e_ident');
    await sendReset(ident);
  }
  async function fgVerify() {
    const code = codeOf('fg');
    if (code.length !== 6) return showErr('fg', 'login_e_code');
    const r = await call('fg', '/api/auth/otp/verify', { identifier: pending.fg, code, purpose: 'reset' });
    if (!r) return;
    if (!r.ok) return fail('fg', r.status, r.j);
    resetToken = r.j.resetToken;
    $('#fg-code').hidden = true; $('#fg-newpw').hidden = false;
    $('#fgPw').focus();
  }
  async function fgSave(e) {
    e.preventDefault(); showErr('fg', null);
    const password = $('#fgPw').value, username = $('#fgUser').value.trim();
    if (password.length < 8) return showErr('fg', 'au_e_pw');
    if (username && !USER_RE.test(username)) return showErr('fg', 'au_e_username');
    const r = await call('fg', '/api/auth/password/reset', { resetToken, password, username });
    if (!r) return;
    if (!r.ok) return fail('fg', r.status, r.j);
    saveCredential(r.j.user.username || r.j.user.phone, password, r.j.user);
    remember(r.j.user); goHome();
  }

  // ---------- sign up ----------
  const upValues = () => ({
    name: $('#upName').value.trim(), shop: $('#upShop').value.trim(), phone: digits($('#upPhone').value),
    username: $('#upUser').value.trim(), password: $('#upPw').value, agree: $('#upAgree').checked,
  });
  function upCheck(v) {
    if (v.name.length < 2) return 'au_e_name';
    if (v.shop.length < 2) return 'au_e_shop';
    if (!validPhone(v.phone)) return 'login_e_phone';
    if (!USER_RE.test(v.username)) return 'au_e_username';
    if (v.password.length < 8) return 'au_e_pw';
    if (!v.agree) return 'au_e_agree';
    return '';
  }
  async function upSubmit(e) {
    e.preventDefault(); showErr('up', null);
    const v = upValues();
    const bad = upCheck(v);
    if (bad) return showErr('up', bad);
    // first press (or the number was changed): send the code. Second press: create the account.
    if (pending.up !== v.phone) return void sendSignup(v.phone);
    const code = codeOf('up');
    if (code.length !== 6) return showErr('up', 'login_e_code');
    const r = await call('up', '/api/auth/signup', {
      name: v.name, shopName: v.shop, phone: v.phone, username: v.username, password: v.password, agree: v.agree,
      code, language: I18N.lang,
    });
    if (!r) return;
    if (!r.ok) return fail('up', r.status, r.j);
    saveCredential(v.phone, v.password, r.j.user);
    remember(r.j.user); goHome();
  }
  function renderButtons() {
    $('#upSubmit').textContent = I18N.t(pending.up ? 'au_create' : 'au_send_otp');
  }

  // ---------- accounts used on this device ----------
  function accounts() { try { return JSON.parse(store.get(ACCOUNTS) || '[]'); } catch { return []; } }
  function remember(u) {
    const id = u && (u.phone ? u.phone.slice(-10) : u.username);
    if (!id) return;
    const list = [{ id, name: u.name || u.shopName || '' }, ...accounts().filter((a) => a.id !== id)].slice(0, 3);
    store.set(ACCOUNTS, JSON.stringify(list));
  }
  function renderSaved() {
    const a = accounts()[0];
    $('#saved').hidden = !a; $('#notYou').hidden = !a;
    if (!a) return;
    $('#savedAv').textContent = (a.name || a.id).trim().charAt(0).toUpperCase();
    $('#savedName').textContent = a.name || '';
    $('#savedId').textContent = /^\d+$/.test(a.id) ? '+91 ••••• ' + a.id.slice(-4) : a.id;
  }
  // one tap on the saved account: fill the username box and go to the password box (the browser can fill the password)
  function useSaved() {
    const a = accounts()[0];
    if (!a) return;
    setTab('pass');
    $('#ident').value = a.id;
    $('#pw').focus();
  }
  // Browsers with the Credential Management API (Chrome, Edge, Android) keep the login for next time and offer it in one tap.
  function saveCredential(id, password, user) {
    try {
      if (window.PasswordCredential && navigator.credentials) {
        navigator.credentials.store(new PasswordCredential({ id, password, name: (user && user.name) || id })).catch(() => {});
      }
    } catch { /* not supported */ }
  }
  async function offerSaved() {
    try {
      if (!window.PasswordCredential || !navigator.credentials) return;
      const c = await navigator.credentials.get({ password: true, mediation: 'optional' });
      if (c && c.password) { $('#ident').value = c.id; $('#pw').value = c.password; }
    } catch { /* nothing saved, or the person closed the choice */ }
  }

  function goHome() {
    const n = new URLSearchParams(location.search).get('next');
    location.replace(n && n.startsWith('/') && !n.startsWith('//') ? n : '/');
  }

  // ---------- drawing (also run on a language change) ----------
  function apply() {
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = I18N.t(el.dataset.i18n, el.dataset.n ? { n: el.dataset.n } : {});
    });
    for (const l of I18N.codes) {
      const b = $('#' + l);
      if (b) { b.classList.toggle('on', l === I18N.lang); b.setAttribute('aria-pressed', l === I18N.lang); }
    }
    for (const p of ['in', 'up', 'fg']) {
      if (errs[p]) showErr(p, errs[p][0], errs[p][1]);
      const sent = $('#' + p + '-sent');
      if (sent && sentTo[p]) sent.textContent = I18N.t('login_sent', { phone: sentTo[p] });
    }
    renderSaved(); renderButtons(); tick();
  }

  // ---------- wiring ----------
  for (const l of I18N.codes) $('#' + l).onclick = () => { I18N.lang = l; store.set('dd_lang', l); apply(); };
  $('#segIn').onclick = () => show('in');
  $('#segUp').onclick = () => { show('up'); renderButtons(); };
  $('#toUp').onclick = () => { show('up'); renderButtons(); };
  $('#toIn').onclick = () => show('in');
  $('#tabOtp').onclick = () => setTab('otp');
  $('#tabPass').onclick = () => setTab('pass');
  $('#formOtp').onsubmit = sendIn;
  $('#formPass').onsubmit = signIn;
  $('#forgotLink').onclick = () => startForgot($('#ident').value.trim());
  $('#offerBtn').onclick = () => startForgot($('#ident').value.trim());
  $('#saved').onclick = useSaved;
  $('#notYou').onclick = () => { store.del(ACCOUNTS); renderSaved(); };
  $('#in-verify').onclick = verifyIn;
  $('#in-input').addEventListener('input', () => { if (codeOf('in').length === 6) verifyIn(); });
  $('#in-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') verifyIn(); });
  $('#in-change').onclick = () => { hideCode('in'); $('#phone').focus(); };
  $('#in-resend').onclick = () => { if (!left) sendLogin(pending.in); };
  $('#guest').onclick = async () => {
    const r = await call('in', '/api/auth/guest', {});
    if (r && r.ok) location.replace('/');
    else if (r) fail('in', r.status, r.j);
  };

  $('#fgBack').onclick = () => show('in');
  $('#formFg').onsubmit = fgSend;
  $('#fg-verify').onclick = fgVerify;
  $('#fg-input').addEventListener('input', () => { if (codeOf('fg').length === 6) fgVerify(); });
  $('#fg-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') fgVerify(); });
  $('#fg-change').onclick = () => { hideCode('fg'); $('#fgIdent').focus(); };
  $('#fg-resend').onclick = () => { if (!left) sendReset(pending.fg); };
  $('#formNewPw').onsubmit = fgSave;

  $('#formUp').onsubmit = upSubmit;
  $('#up-input').addEventListener('input', () => { if (codeOf('up').length === 6) $('#formUp').requestSubmit(); });
  $('#upPhone').addEventListener('input', () => {   // a different number needs its own code
    if (pending.up && digits($('#upPhone').value) !== pending.up) { hideCode('up'); renderButtons(); }
  });
  $('#up-change').onclick = () => { hideCode('up'); renderButtons(); $('#upPhone').focus(); };
  $('#up-resend').onclick = () => { if (!left) sendSignup(pending.up); };

  document.querySelectorAll('[data-eye]').forEach((b) => {
    b.onclick = () => { const i = document.getElementById(b.dataset.eye); i.type = i.type === 'password' ? 'text' : 'password'; };
  });

  // ---------- start ----------
  const q = new URLSearchParams(location.search);
  const notice = { off: 'au_social_off', failed: 'au_social_failed', disabled: 'au_e_disabled' }[q.get('social')];
  if (notice) showErr('in', notice);
  renderSaved(); apply();
  // already signed in: go to the dashboard. A guest-only button shows only when the server allows guests.
  fetch('/api/auth/me').then((r) => r.json()).then((j) => {
    if (j.user) return location.replace('/');
    $('#guest').hidden = !j.guestAllowed;
  }).catch(() => { /* server unreachable: the form will say so when used */ });
})();
