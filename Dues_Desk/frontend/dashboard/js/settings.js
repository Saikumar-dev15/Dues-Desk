// Settings page. Four sections, chosen with the list on the left (and with #general, #notifications, #security, #appearance in the address):
//   General        language, currency, time zone, week start      -> saved with "Save changes" (localStorage, see prefs.js)
//   Notifications  pause, reminder switches, channels             -> saved at once with /api/settings/set
//   Security       safety switches, this device, log out          -> saved at once with /api/settings/set
//   Appearance     light / dark, accent colour, Reduce motion      -> applied and saved at once (localStorage, see prefs.js)
(() => {
  'use strict';
  const { t, $, esc, api, toast, I, store, applyStatic, onRender } = Shell;
  const P = window.DDPrefs;

  const SECTIONS = [['general', 'set_general', I.settings], ['notifications', 'set_notif', I.bell], ['security', 'set_sec', I.lock], ['appearance', 'set_app', I.palette]];
  const ACCENT = { orange: ['#E8532A', '#F78250'], blue: ['#2F6BFF', '#6D9BFF'], green: ['#12995A', '#3CC585'], purple: ['#7B3FE4', '#A878FF'], pink: ['#D6246E', '#F0629B'], teal: ['#0C8F9C', '#2FC3CF'], graphite: ['#3B4252', '#6B7385'] };
  const ZONES = ['Asia/Kolkata', 'Asia/Dubai', 'Asia/Singapore', 'Asia/Dhaka', 'Asia/Kathmandu', 'Asia/Colombo', 'Europe/London', 'Europe/Paris', 'America/New_York', 'America/Los_Angeles', 'Australia/Sydney', 'UTC'];
  const CONTROLS = [['remindDue', I.bell], ['includeUpi', I.arrow], ['smartTone', I.star]];
  const CHANNELS = ['whatsapp', 'sms', 'voice', 'email', 'chat', 'alerts'];
  const LIVE = ['chat', 'alerts'];                       // the other channels are only saved as a preference until a provider is connected
  const MOTION_ICON = '<svg viewBox="0 0 24 24"><path d="M3 8c3-4 6 4 9 0s6 4 9 0M3 16c3-4 6 4 9 0s6 4 9 0"/></svg>';

  let sec = 'general', A = null;

  const valid = (s) => SECTIONS.some(([k]) => k === s);
  const fromHash = () => { const h = location.hash.slice(1); return valid(h) ? h : 'general'; };

  function zoneLabel(z) {
    try {
      const p = new Intl.DateTimeFormat('en-US', { timeZone: z, timeZoneName: 'longOffset' }).formatToParts(new Date()).find((x) => x.type === 'timeZoneName');
      return p ? `${z} (${p.value})` : z;
    } catch { return z; }
  }

  const sw = (on, attrs, label) => `<button class="tgl" role="switch" aria-checked="${on}" aria-label="${esc(label)}" ${attrs}><i></i></button>`;
  const row = (icon, title, desc, control) => `<div class="ctl"><span class="ctl-ico">${icon}</span><div class="ctl-t"><b>${title}</b>${desc ? `<small>${desc}</small>` : ''}</div>${control}</div>`;

  // ---------- left list ----------
  function renderNav() {
    $('#setNav').innerHTML = SECTIONS.map(([k, name, icon]) => `<button role="tab" aria-selected="${k === sec}" data-s="${k}"><span class="set-ico">${icon}</span><span><b>${t(name)}</b><small>${t(name + '_d')}</small></span></button>`).join('');
  }
  $('#setNav').addEventListener('click', (e) => { const b = e.target.closest('[data-s]'); if (b) location.hash = b.dataset.s; });
  window.addEventListener('hashchange', () => { sec = fromHash(); render(); });

  // ---------- General ----------
  function panelGeneral() {
    const cur = P.get(), zones = ZONES.includes(cur.tz) ? ZONES : [cur.tz].concat(ZONES);
    const opt = (v, label, sel, dis) => `<option value="${esc(v)}" ${sel ? 'selected' : ''} ${dis ? 'disabled' : ''}>${esc(label)}</option>`;
    return `<h2>${t('set_general')}</h2><p class="sub">${t('set_general_sub')}</p>
      <form id="genForm" novalidate>
        <div class="set-grid">
          <div class="field"><label for="fLang">${t('sf_lang')}</label><div class="sel"><select id="fLang">${I18N.LANGS.filter((l) => I18N.allowed().includes(l.code)).map((l) => opt(l.code, l.name + (l.code === 'en' || l.code === 'hi' ? '' : ' (' + l.english + ')'), I18N.lang === l.code)).join('')}</select></div></div>
          <div class="field"><label for="fCur">${t('sf_cur')}</label><div class="sel"><select id="fCur">${opt('INR', 'INR — Indian Rupee (₹)', true)}${['USD — US Dollar', 'EUR — Euro', 'GBP — British Pound', 'AED — UAE Dirham'].map((c) => opt(c, `${c} (${t('soon')})`, false, true)).join('')}</select></div><p class="hint">${t('sf_cur_hint')}</p></div>
          <div class="field"><label for="fTz">${t('sf_tz')}</label><div class="sel"><select id="fTz">${zones.map((z) => opt(z, zoneLabel(z), z === cur.tz)).join('')}</select></div><p class="hint">${t('sf_tz_hint')}</p></div>
          <div class="field"><label for="fWeek">${t('sf_week')}</label><div class="sel"><select id="fWeek">${[['mon', 'wk_mon'], ['sun', 'wk_sun'], ['sat', 'wk_sat']].map(([v, k]) => opt(v, t(k), cur.weekStart === v)).join('')}</select></div></div>
        </div>
        <div class="set-foot"><button class="btn dark" type="submit">${t('set_save')}</button><span class="muted hint">${t('set_auto')}</span></div>
      </form>`;
  }

  // ---------- Notifications ----------
  function panelNotifications() {
    if (!A) return `<h2>${t('set_notif')}</h2><p class="sub">${t('set_notif_sub')}</p>`;
    const S = A.settings, on = CHANNELS.filter((k) => S.channels[k]).length;
    return `<h2>${t('set_notif')}</h2><p class="sub">${t('set_notif_sub')}</p>
      <div class="set-block"><h3>${t('nt_remind')}</h3><div class="ctl-list">
        ${row(I.bell, t('nt_pause'), t('nt_pause_d'), sw(S.paused, 'data-g="" data-k="paused"', t('nt_pause')))}
        ${CONTROLS.map(([k, ic]) => row(ic, t('ctl_' + k), t('ctl_' + k + '_d'), sw(S.controls[k], `data-g="controls" data-k="${k}"`, t('ctl_' + k)))).join('')}
      </div></div>
      <div class="set-block"><h3>${t('mg_channels')} <span class="tag-s">${t('mg_of', { n: on, total: CHANNELS.length })}</span></h3><p class="hint">${t('mg_channels_sub')}</p><div class="ctl-list">
        ${CHANNELS.map((k) => row(I[k === 'chat' ? 'chat' : k === 'alerts' ? 'bell' : k === 'email' ? 'messages' : k === 'voice' ? 'voice' : 'send'], t('ch_' + k), t((S.live || LIVE).includes(k) ? 'ch_live' : 'ch_setup'), sw(S.channels[k], `data-g="channels" data-k="${k}"`, t('ch_' + k)))).join('')}
      </div></div>`;
  }

  // ---------- Security ----------
  function panelSecurity() {
    if (!A) return `<h2>${t('set_sec')}</h2><p class="sub">${t('set_sec_sub')}</p>`;
    const S = A.settings, d = A.device, n = ['confirmPaid', 'confirmRemind', 'maskNumbers'].filter((k) => S.safety[k]).length;
    return `<h2>${t('set_sec')}</h2><p class="sub">${t('set_sec_sub')}</p>
      <div class="set-block"><h3>${t('acc_safety')} <span class="tag-s">${t('acc_n_on', { n })}</span></h3><div class="ctl-list">
        ${['confirmPaid', 'confirmRemind', 'maskNumbers'].map((k) => row(I.lock, t('safe_' + k), t('safe_' + k + '_d'), sw(S.safety[k], `data-g="safety" data-k="${k}"`, t('safe_' + k)))).join('')}
      </div></div>
      <div class="set-block"><h3>${t('acc_sessions')}</h3><div class="ctl-list">
        ${row(I.overview, `${esc(d.browser)}${d.system ? ' · ' + esc(d.system) : ''}`, t('acc_now'), `<span class="tg t-green">${t('acc_this')}</span>`)}
        ${row(I.logout, t('sc_logout'), t('sc_logout_d'), `<button class="btn light" id="secLogout">${t('sc_logout_btn')}</button>`)}
      </div><p class="hint" style="margin-top:8px">${t('acc_nologin')}</p></div>`;
  }

  // ---------- Appearance ----------
  function panelAppearance() {
    const theme = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light', accent = P.accent(), off = P.motionOff();
    const sysOff = store.get('dd_motion') === null && off;      // off only because the device asks for it
    return `<h2>${t('set_app')}</h2><p class="sub">${t('set_app_sub')}</p>
      <div class="set-block"><h3>${t('ap_theme')}</h3><div class="theme-cards">
        ${['light', 'dark'].map((v) => `<button class="theme-card" data-th="${v}" aria-pressed="${theme === v}"><div class="mini-ui ${v}"><span></span><div><i></i><i></i></div></div><b><i></i>${t('ap_' + v)}</b></button>`).join('')}
      </div></div>
      <div class="set-block"><h3>${t('ap_accent')}</h3><p class="hint">${t('ap_accent_d')}</p><div class="swatches">
        ${P.accents.map((k) => `<button class="sw-btn" data-ac="${k}" aria-pressed="${accent === k}" style="--c1:${ACCENT[k][0]};--c2:${ACCENT[k][1]}"><i><svg viewBox="0 0 24 24" fill="none"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg></i>${t('ac_' + k)}</button>`).join('')}
      </div>
      <div class="preview" aria-label="${esc(t('ap_preview'))}"><button class="btn accent" tabindex="-1">${t('ap_pv_btn')}</button><span class="chip chip-red">${t('ap_pv_chip')}</span><div class="pv-bar gl-prog"><i style="width:64%"></i></div></div></div>
      <div class="set-block"><div class="ctl-list">
        ${row(MOTION_ICON, t('ap_motion'), t('ap_motion_d') + (sysOff ? ' ' + t('ap_motion_sys') : ''), sw(off, 'data-mo', t('ap_motion')))}
      </div></div>`;
  }

  // ---------- events ----------
  const PANELS = { general: panelGeneral, notifications: panelNotifications, security: panelSecurity, appearance: panelAppearance };
  function render() { renderNav(); $('#panel').innerHTML = PANELS[sec](); }
  onRender(render);

  $('#panel').addEventListener('submit', (e) => {
    if (e.target.id !== 'genForm') return;
    e.preventDefault();
    P.set({ tz: $('#fTz').value, weekStart: $('#fWeek').value });
    const lang = $('#fLang').value;
    if (lang !== I18N.lang) { const b = document.getElementById(lang); if (b) b.click(); else { I18N.lang = lang; store.set('dd_lang', lang); applyStatic(); } }
    render();
    toast(t('set_saved'));
  });

  $('#panel').addEventListener('click', async (e) => {
    const th = e.target.closest('[data-th]'), ac = e.target.closest('[data-ac]'), mo = e.target.closest('[data-mo]'), tg = e.target.closest('.tgl[data-k]');
    if (th) { Shell.setTheme(th.dataset.th); render(); }
    else if (ac) { P.setAccent(ac.dataset.ac); render(); }
    else if (mo) { P.setMotionOff(mo.getAttribute('aria-checked') !== 'true'); render(); }
    else if (e.target.closest('#secLogout')) Shell.logoutDialog();
    else if (tg && A) {
      const g = tg.dataset.g, k = tg.dataset.k, S = A.settings, was = g ? S[g][k] : S.paused;
      if (g) S[g][k] = !was; else S.paused = !was;
      render();
      try { A.settings = await api('/api/settings/set', { method: 'POST', body: g ? { group: g, key: k, value: !was } : { key: k, value: !was } }); Shell.setSettings(A.settings); }
      catch { if (g) S[g][k] = was; else S.paused = was; toast(t('inv_err')); }
      render();
    }
  });

  async function load() { try { A = await api('/api/account'); Shell.setSettings(A.settings); render(); } catch { toast(t('err')); } }
  sec = fromHash(); applyStatic(); render(); load();
})();
