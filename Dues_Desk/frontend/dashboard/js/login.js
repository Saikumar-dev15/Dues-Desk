// Sign in, create account and password reset for duesdesk. Talks to /api/auth/* (db/auth.py, db/social.py).
// Sign in: username or mobile number + password. When the password is wrong or forgotten, the person chooses
// between "Log in with a code" (recommended, first) and "reset my password" (a small option below it).
// Create account: username, details, the 1-or-2 languages, password, then the 6-digit code to the mobile.
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
    del: (k) => { try { localStorage.removeItem(k); } catch { /* private mode */ } },
  };
  const ACCOUNTS = 'dd_accounts';   // accounts used on THIS device: id (mobile or username) + name. No passwords.
  const USER_RE = /^[A-Za-z][A-Za-z0-9_.]{2,19}$/;
  const CODE_LEN = 6;
  I18N.lang = store.get('dd_lang') || 'en';

  // ---------- helpers ----------
  const digits = (s) => s.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '').replace(/^0(?=\d{10}$)/, '');
  const validPhone = (p) => /^[6-9]\d{9}$/.test(p);
  const codeOf = (p) => $('#' + p + '-input').value.replace(/\D/g, '').slice(0, CODE_LEN);
  const ERR = {
    bad_phone: 'login_e_phone', bad_code: 'login_e_code', bad_identifier: 'au_e_ident', no_account: 'au_e_no_account',
    phone_taken: 'au_e_taken_phone', username_taken: 'au_e_taken_user', bad_username: 'au_e_username', bad_name: 'au_e_name',
    bad_shop: 'au_e_shop', weak_password: 'au_e_pw', must_agree: 'au_e_agree', code_expired: 'login_e_expired',
    reset_expired: 'au_e_reset_expired', account_disabled: 'au_e_disabled', no_phone_on_account: 'au_e_no_phone',
    too_many_requests: 'login_e_many', too_many_attempts: 'login_e_many', sms_failed: 'login_e_sms', sms_not_configured: 'login_e_sms',
    bad_credentials: 'au_e_bad', wrong_password: 'au_e_wrong_pw', wrong_code: 'login_e_wrong', guest_off: 'login_e_server',
    pick_one_or_two: 's_e_pick',
  };

  // Phone keyboards capitalise the first letter, 'correct' words and add a space after them. Switch that off for every password box (also while the
  // eye shows the password as text) and for the username / number box.
  document.querySelectorAll('input[type="password"], #ident, input[autocomplete="username"]').forEach((i) => {
    i.setAttribute('autocapitalize', 'off'); i.setAttribute('autocorrect', 'off'); i.setAttribute('spellcheck', 'false');
  });

  // ---------- messages (kept so a language change can redraw them) ----------
  const errs = {};
  function showErr(p, key, params) {
    errs[p] = key ? [key, params] : null;
    const el = $('#' + p + '-err');
    if (el) el.textContent = key ? I18N.t(key, params || {}) : '';
  }
  function fail(p, status, j) {
    const key = status === 429 ? 'login_e_many' : (ERR[j.error] || 'login_e_server');
    showErr(p, key, { n: j.attemptsLeft ?? 0, host: location.host });   // host: the message says WHICH server answered
  }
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

  // ---------- the six code boxes ----------
  // Each code field is one hidden input; six boxes show what is typed. Paste, SMS autofill and the keyboard all work.
  function drawDigits(p) {
    const input = $('#' + p + '-input');
    const box = input.closest('.sg-digits');
    if (!box) return;
    let cells = box.querySelectorAll('.sg-dbox');
    if (cells.length !== CODE_LEN) {
      box.querySelectorAll('.sg-dbox').forEach((c) => c.remove());
      for (let i = 0; i < CODE_LEN; i++) {
        const c = document.createElement('span');
        c.className = 'sg-dbox';
        box.insertBefore(c, input);
      }
      cells = box.querySelectorAll('.sg-dbox');
    }
    const v = codeOf(p);
    cells.forEach((c, i) => { c.textContent = v[i] || ''; c.classList.toggle('on', i === v.length && v.length < CODE_LEN); });
  }
  function mountDigits() {
    ['ot', 'up', 'fg'].forEach((p) => {
      const input = $('#' + p + '-input');
      if (!input) return;
      input.addEventListener('input', () => { input.value = codeOf(p); drawDigits(p); });
      drawDigits(p);
    });
  }

  // ---------- the code screens: ot (mobile sign-in), up (create account), fg (reset) ----------
  const pending = { ot: '', up: '', fg: '' };   // the mobile number (ot in phone mode, up) or the typed username/number (ot in ident mode, fg)
  const sentTo = { ot: '', up: '', fg: '' };
  let otMode = 'phone';                          // 'phone' or 'ident'
  let otBack = 'in';                             // where "Back" on the code screen goes
  let left = 0, timer = null;
  const sentText = (p) => (p === 'ot' ? sentTo[p] : I18N.t('login_sent', { phone: sentTo[p] }));
  function tick() {
    for (const p of ['ot', 'up', 'fg']) {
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
  // the title and line above the sign-in code: "Sign in with a mobile code" before sending, "Verify it's you" after
  let otHead = ['s_otp_title', 's_otp_sub'];
  function applyOtHead() {
    $('#otTitle').textContent = I18N.t(otHead[0]);
    $('#otSub').textContent = I18N.t(otHead[1]);
  }
  function showCode(p, masked, devCode) {
    sentTo[p] = masked;
    $('#' + p + '-code').hidden = false;
    if (p === 'fg') { $('#fg-ident').hidden = true; $('#fg-newpw').hidden = true; }
    if (p === 'ot') {
      $('#formOtp').hidden = true;
      otHead = ['s_verify_title', 's_verify_sub']; applyOtHead();
    }
    $('#' + p + '-input').value = '';
    $('#' + p + '-sent').textContent = sentText(p);
    const dev = $('#dev');
    dev.hidden = !devCode; dev.textContent = devCode ? 'Demo code: ' + devCode : '';   // only when the server echoes codes
    drawDigits(p);
    $('#' + p + '-input').focus();
    countdown();
  }
  function hideCode(p) {
    pending[p] = '';
    const box = $('#' + p + '-code');
    if (box) box.hidden = true;
    if (p === 'fg') { $('#fg-ident').hidden = false; $('#fg-newpw').hidden = true; }
    if (p === 'ot') { $('#formOtp').hidden = otMode === 'ident'; otHead = ['s_otp_title', 's_otp_sub']; applyOtHead(); }
  }

  // ---------- sending codes ----------
  async function sendLogin(phone) {                 // mobile sign-in, phone entered on the screen
    otMode = 'phone'; otBack = 'in';
    showErr('ot', null);
    const r = await call('ot', '/api/auth/otp/request', { phone, purpose: 'login' });
    if (!r) return;
    if (!r.ok) return fail('ot', r.status, r.j);
    pending.ot = phone; sentTo.ot = ''; showCode('ot', r.j.maskedPhone, r.j.devCode);
  }
  async function sendLoginIdent(ident, errP) {      // forgot password: username or number typed on the page
    otMode = 'ident'; otBack = errP === 'ch' ? 'ch' : 'in';
    showErr(errP, null);
    const r = await call(errP, '/api/auth/otp/request', { identifier: ident, purpose: 'login' });
    if (!r) return;
    if (!r.ok) return fail(errP, r.status, r.j);
    pending.ot = ident; show('ot'); showCode('ot', r.j.maskedPhone, r.j.devCode);
  }
  async function sendSignup(phone) {
    showErr('up', null);
    const r = await call('up', '/api/auth/otp/request', { phone, purpose: 'signup' });
    if (!r) return false;
    if (!r.ok) { fail('up', r.status, r.j); return false; }
    pending.up = phone; showCode('up', r.j.maskedPhone, r.j.devCode); renderButtons();
    return true;
  }
  async function sendReset(ident) {
    showErr('fg', null);
    const r = await call('fg', '/api/auth/password/forgot', { identifier: ident });
    if (!r) return;
    if (!r.ok) return fail('fg', r.status, r.j);
    pending.fg = ident; showCode('fg', r.j.maskedPhone, r.j.devCode);
  }

  // ---------- views ----------
  const VIEWS = { in: '#viewIn', ch: '#viewCh', ot: '#viewOt', up: '#viewUp', fg: '#viewFg' };
  function show(v) {
    for (const k of Object.keys(VIEWS)) $(VIEWS[k]).hidden = k !== v;
    window.scrollTo({ top: 0 });
  }
  function openChooser() {                          // "Forgot password?"
    show('ch');
    $('#chIdent').value = $('#ident').value.trim();
    showErr('ch', null);
  }

  // ---------- sign in with username / mobile + password (the main way) ----------
  async function signIn(e) {
    e.preventDefault(); showErr('in', null); hideOffer();
    const identifier = $('#ident').value.trim(), password = $('#pw').value;
    if (!identifier) return showErr('in', 'au_e_ident');
    if (!password) return showErr('in', 'au_e_pw_empty');
    const r = await call('in', '/api/auth/signin', { identifier, password });
    if (!r) return;
    if (!r.ok) {
      fail('in', r.status, r.j);
      if (r.j.canUseOtp) $('#in-offer').hidden = false;   // wrong password: the two choices appear
      return;
    }
    saveCredential(identifier, password, r.j.user);
    remember(r.j.user); goHome(r.j.user);
  }
  function hideOffer() { $('#in-offer').hidden = true; }

  // ---------- sign in with a mobile code (phone entered here, or the forgot-password choice) ----------
  async function sendOt(e) {
    e.preventDefault(); showErr('ot', null);
    const p = digits($('#phone').value);
    if (!validPhone(p)) return showErr('ot', 'login_e_phone');
    await sendLogin(p);
  }
  async function verifyOt() {
    const code = codeOf('ot');
    if (code.length !== CODE_LEN) return showErr('ot', 'login_e_code');
    const body = otMode === 'ident'
      ? { identifier: pending.ot, code, purpose: 'login' }
      : { phone: pending.ot, code, purpose: 'login' };
    const r = await call('ot', '/api/auth/otp/verify', body);
    if (!r) return;
    if (!r.ok) return fail('ot', r.status, r.j);
    remember(r.j.user); goHome(r.j.user);
  }
  function backFromCode() {
    if (otBack === 'ch') { hideCode('ot'); show('ch'); return; }
    if (otMode === 'ident') { hideCode('ot'); show('in'); return; }
    hideCode('ot'); show('in');
  }

  // ---------- forgot password: reset with a code (the second option) ----------
  let resetToken = '';
  function startForgot(ident) {
    show('fg'); hideCode('fg'); showErr('fg', null);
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
    if (code.length !== CODE_LEN) return showErr('fg', 'login_e_code');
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
    remember(r.j.user); goHome(r.j.user);
  }

  // ---------- create account: username, details, languages, password, then the code ----------
  const picks = [];
  function renderLangs() {
    document.querySelectorAll('#upLangs .sg-lang').forEach((b) => {
      const i = picks.indexOf(b.dataset.code);
      const on = i >= 0;
      b.classList.toggle('on', on);
      b.disabled = !on && picks.length >= 2;
      b.setAttribute('aria-pressed', String(on));
      let badge = b.querySelector('.sg-lbadge');
      if (!badge) { badge = document.createElement('i'); badge.className = 'sg-lbadge'; b.appendChild(badge); }
      badge.textContent = on ? I18N.t(i === 0 ? 's_lang_main' : 's_lang_second') : '';
    });
    $('#langHint').textContent = picks.length === 0 ? I18N.t('s_langs_none') : I18N.t(picks.length === 2 ? 's_langs_two' : 's_langs_one');
  }
  function toggleLang(code) {
    const i = picks.indexOf(code);
    if (i >= 0) picks.splice(i, 1);
    else if (picks.length < 2) picks.push(code);
    renderLangs();
  }
  const upValues = () => ({
    username: $('#upUser').value.trim(), name: $('#upName').value.trim(), shop: $('#upShop').value.trim(),
    phone: digits($('#upPhone').value), password: $('#upPw').value, agree: $('#upAgree').checked, languages: [...picks],
  });
  function upCheck(v) {
    if (!USER_RE.test(v.username)) return 'au_e_username';
    if (v.name.length < 2) return 'au_e_name';
    if (v.shop.length < 2) return 'au_e_shop';
    if (!validPhone(v.phone)) return 'login_e_phone';
    if (!v.languages.length) return 's_e_pick';
    if (v.password.length < 8) return 'au_e_pw';
    if (!v.agree) return 'au_e_agree';
    return '';
  }
  async function upSubmit(e) {
    e.preventDefault(); showErr('up', null);
    const v = upValues();
    const bad = upCheck(v);
    if (bad) return showErr('up', bad);
    if (pending.up !== v.phone) return void sendSignup(v.phone);   // first press (or the number changed): send the code
    const code = codeOf('up');
    if (code.length !== CODE_LEN) return showErr('up', 'login_e_code');
    const r = await call('up', '/api/auth/signup', {
      username: v.username, name: v.name, shopName: v.shop, phone: v.phone, password: v.password,
      agree: v.agree, languages: v.languages, code,
    });
    if (!r) return;
    if (!r.ok) return fail('up', r.status, r.j);
    saveCredential(v.phone, v.password, r.j.user);
    remember(r.j.user); goHome(r.j.user);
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
  function useSaved() {
    const a = accounts()[0];
    if (!a) return;
    $('#ident').value = a.id;
    $('#pw').focus();
  }
  function saveCredential(id, password, user) {   // browsers with the Credential Management API keep the login for next time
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

  // After signing in: a new account always has its languages; a Google/Facebook account may not, so it picks them.
  function goHome(user) {
    if (user) {
      const picks = user.languages || [];
      if (!picks.length) return location.replace('/choose-language');
      store.set('dd_langs', JSON.stringify(picks));
      store.set('dd_lang', user.language || picks[0]);
    }
    const n = new URLSearchParams(location.search).get('next');
    location.replace(n && n.startsWith('/') && !n.startsWith('//') ? n : '/');
  }

  // ---------- drawing (also run on a language change) ----------
  function apply() {
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = I18N.t(el.dataset.i18n, el.dataset.n ? { n: el.dataset.n } : {});
    });
    document.querySelectorAll('[data-i18n-ph]').forEach((el) => { el.placeholder = I18N.t(el.dataset.i18nPh); });
    applyOtHead();
    for (const p of ['in', 'ch', 'ot', 'up', 'fg']) {
      if (errs[p]) showErr(p, errs[p][0], errs[p][1]);
    }
    for (const p of ['ot', 'up', 'fg']) {
      const sent = $('#' + p + '-sent');
      if (sent && sentTo[p]) sent.textContent = sentText(p);
    }
    renderSaved(); renderButtons(); renderLangs(); tick();
  }

  // ---------- wiring ----------
  $('#formPass').onsubmit = signIn;
  $('#forgotLink').onclick = openChooser;
  $('#offerCode').onclick = () => sendLoginIdent($('#ident').value.trim(), 'in');
  $('#offerReset').onclick = () => startForgot($('#ident').value.trim());
  $('#useCode').onclick = () => { otMode = 'phone'; otBack = 'in'; hideCode('ot'); show('ot'); $('#formOtp').hidden = false; $('#phone').focus(); };
  $('#saved').onclick = useSaved;
  $('#notYou').onclick = () => { store.del(ACCOUNTS); renderSaved(); };
  $('#toUp').onclick = () => { show('up'); renderButtons(); renderLangs(); };
  $('#guest').onclick = async () => {
    const r = await call('in', '/api/auth/guest', {});
    if (r && r.ok) location.replace('/');
    else if (r) fail('in', r.status, r.j);
  };

  $('#chBack').onclick = () => show('in');
  $('#chCode').onclick = () => {
    const v = $('#chIdent').value.trim();
    if (!v) return showErr('ch', 'au_e_ident');
    sendLoginIdent(v, 'ch');
  };
  $('#chReset').onclick = () => {
    const v = $('#chIdent').value.trim();
    if (!v) return showErr('ch', 'au_e_ident');
    startForgot(v);
  };

  $('#otBack').onclick = backFromCode;
  $('#formOtp').onsubmit = sendOt;
  $('#ot-verify').onclick = verifyOt;
  $('#ot-input').addEventListener('input', () => { if (codeOf('ot').length === CODE_LEN) verifyOt(); });
  $('#ot-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') verifyOt(); });
  $('#ot-change').onclick = () => {
    if (otMode === 'ident') return backFromCode();
    hideCode('ot'); $('#phone').focus();
  };
  $('#ot-resend').onclick = () => { if (!left) (otMode === 'ident' ? sendLoginIdent(pending.ot, 'ot') : sendLogin(pending.ot)); };

  $('#fgBack').onclick = () => show('in');
  $('#formFg').onsubmit = fgSend;
  $('#fg-verify').onclick = fgVerify;
  $('#fg-input').addEventListener('input', () => { if (codeOf('fg').length === CODE_LEN) fgVerify(); });
  $('#fg-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') fgVerify(); });
  $('#fg-change').onclick = () => { hideCode('fg'); $('#fgIdent').focus(); };
  $('#fg-resend').onclick = () => { if (!left) sendReset(pending.fg); };
  $('#formNewPw').onsubmit = fgSave;

  $('#upBack').onclick = () => show('in');
  $('#toIn').onclick = () => show('in');
  $('#formUp').onsubmit = upSubmit;
  document.querySelectorAll('#upLangs .sg-lang').forEach((b) => { b.onclick = () => toggleLang(b.dataset.code); });
  $('#up-input').addEventListener('input', () => { if (codeOf('up').length === CODE_LEN) $('#formUp').requestSubmit(); });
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
  mountDigits();
  renderSaved(); apply();
  fetch('/api/auth/me').then((r) => r.json()).then((j) => {
    if (j.user) return goHome(j.user);
    $('#guest').hidden = !j.guestAllowed;
  }).catch(() => { /* server unreachable: the form says so when used */ });
})();
