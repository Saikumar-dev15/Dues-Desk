// Dashboard text in Hindi and English.
// t('key', { n: 3 }) fills {n}. If a key has a "_one" twin (dues_one) it is used when n is exactly 1.
(() => {
  'use strict';
  const DICT = {
    en: {
      nav_overview: 'Overview', nav_buyers: 'Buyers', nav_dues: 'Dues', nav_payments: 'Payments',
      tip_overview: 'Overview', tip_voice: 'Voice assistant', tip_dues: 'All dues', tip_buyers: 'Buyers', tip_payments: 'Payment details', tip_light: 'Light', tip_dark: 'Dark',
      profile_name: 'My Shop', profile_sub: 'Demo account',
      greet_morning: 'Good morning', greet_afternoon: 'Good afternoon', greet_evening: 'Good evening',
      greet_sub: 'See who owes you, how much is overdue, and who to remind first.',
      updated: 'Updated {time}',
      hero_title: 'Total pending', dues_one: '{n} due', dues_many: '{n} dues', buyers_one: '{n} buyer', buyers_many: '{n} buyers',
      chip_ontime: 'All on time', btn_add: 'Add due', btn_remind: 'Send reminder',
      pay_title: 'Payment details', pay_sub: 'Where your buyers pay you', pay_ready: '{n} of 3 ready',
      pay_upi: 'UPI ID', pay_bank: 'Bank account', pay_qr: 'UPI QR',
      st_active: 'Active', st_demo: 'Demo', st_missing: 'Not added', pay_add: 'Add', pay_soon: 'Next feature',
      pay_note: 'Reminders currently carry a demo UPI ID. Adding your real bank details is the next step.',
      card_overdue: 'Overdue amount', card_week: 'Due this week', card_later: 'Due later', card_promises: 'New promises',
      sub_oldest: 'Oldest is {n} days late', sub_oldest_one: 'Oldest is {n} day late', sub_none_late: 'Nothing is late',
      sub_replied: '{n} buyers gave a new date', sub_replied_one: '{n} buyer gave a new date', sub_no_replies: 'No replies yet',
      chart_title: 'Dues by week', chart_sub: 'Grouped by the date each buyer promised to pay', leg_overdue: 'Overdue', leg_upcoming: 'Upcoming', earlier: 'Earlier',
      buyers_title: 'Pending by buyer', chase_title: 'Chase first', chase_line: '{amount} · {n} days late', chase_line_one: '{amount} · {n} day late',
      tone_gentle: 'A gentle reminder fits.', tone_firm: 'A firm reminder fits.', tone_final: 'A final reminder fits.', chase_btn: 'Remind', none_late: 'Nothing is late right now.',
      tbl_title: 'All dues', col_ref: 'Ref', col_buyer: 'Buyer', col_for: 'For', col_amount: 'Amount', col_date: 'Promised on', col_status: 'Status',
      f_all: 'All', f_overdue: 'Overdue', f_week: 'This week', f_later: 'Later',
      s_overdue: '{n} days late', s_overdue_one: '{n} day late', s_today: 'Due today', s_soon: 'In {n} days', s_soon_one: 'In {n} day', s_new: 'New promise: {date}', sample: 'Sample',
      empty: 'No dues yet. Add your first one with the mic.', empty_btn: 'Add by voice', empty_filter: 'Nothing in this filter.',
      err: "Couldn't load the dashboard. Check that the server is running.",
    },
    hi: {
      nav_overview: 'ओवरव्यू', nav_buyers: 'ग्राहक', nav_dues: 'बकाया', nav_payments: 'भुगतान',
      tip_overview: 'ओवरव्यू', tip_voice: 'वॉइस असिस्टेंट', tip_dues: 'सारे बकाया', tip_buyers: 'ग्राहक', tip_payments: 'भुगतान की जानकारी', tip_light: 'लाइट', tip_dark: 'डार्क',
      profile_name: 'मेरी दुकान', profile_sub: 'डेमो अकाउंट',
      greet_morning: 'सुप्रभात', greet_afternoon: 'नमस्कार', greet_evening: 'शुभ संध्या',
      greet_sub: 'देखिए किसपर कितना बकाया है, कितना देर हो चुका है और सबसे पहले किसे reminder भेजना है।',
      updated: 'अपडेट: {time}',
      hero_title: 'कुल बकाया', dues_one: '{n} due', dues_many: '{n} dues', buyers_one: '{n} ग्राहक', buyers_many: '{n} ग्राहक',
      chip_ontime: 'सब समय पर', btn_add: 'नया due जोड़ें', btn_remind: 'Reminder भेजें',
      pay_title: 'भुगतान की जानकारी', pay_sub: 'जहाँ आपके ग्राहक आपको पैसे भेजेंगे', pay_ready: '3 में से {n} तैयार',
      pay_upi: 'UPI ID', pay_bank: 'बैंक खाता', pay_qr: 'UPI QR',
      st_active: 'चालू', st_demo: 'डेमो', st_missing: 'जोड़ा नहीं', pay_add: 'जोड़ें', pay_soon: 'अगला फ़ीचर',
      pay_note: 'अभी reminder में डेमो UPI ID जाती है। आपकी असली बैंक जानकारी जोड़ने का हिस्सा अगले चरण में आएगा।',
      card_overdue: 'देर वाला बकाया', card_week: 'इस हफ्ते देय', card_later: 'बाद में देय', card_promises: 'नए वादे',
      sub_oldest: 'सबसे पुराना {n} दिन देर', sub_none_late: 'कुछ भी देर नहीं',
      sub_replied: '{n} ग्राहक ने नई तारीख दी', sub_no_replies: 'अभी कोई जवाब नहीं',
      chart_title: 'हफ्ते के हिसाब से बकाया', chart_sub: 'ग्राहक ने जिस तारीख को देने का वादा किया, उसके हिसाब से', leg_overdue: 'देर', leg_upcoming: 'आगे', earlier: 'पहले',
      buyers_title: 'ग्राहक के हिसाब से बकाया', chase_title: 'सबसे पहले इन्हें', chase_line: '{amount} · {n} दिन देर',
      tone_gentle: 'नरम reminder ठीक रहेगा।', tone_firm: 'सख्त reminder ठीक रहेगा।', tone_final: 'आखिरी reminder ठीक रहेगा।', chase_btn: 'Reminder', none_late: 'अभी कुछ भी देर नहीं है।',
      tbl_title: 'सारे बकाया', col_ref: 'नंबर', col_buyer: 'ग्राहक', col_for: 'किस लिए', col_amount: 'रकम', col_date: 'वादे की तारीख', col_status: 'स्थिति',
      f_all: 'सभी', f_overdue: 'देर', f_week: 'इस हफ्ते', f_later: 'बाद में',
      s_overdue: '{n} दिन देर', s_today: 'आज देय', s_soon: '{n} दिन में', s_new: 'नया वादा: {date}', sample: 'नमूना',
      empty: 'अभी कोई due नहीं है। माइक से पहला due जोड़िए।', empty_btn: 'बोलकर जोड़ें', empty_filter: 'इस फ़िल्टर में कुछ नहीं है।',
      err: 'डैशबोर्ड लोड नहीं हो सका। जाँचिए कि server चल रहा है।',
    },
  };

  // ---- languages ----
  // To add another language: add a line here, give the backend the same code (lang_south.py / sarvam.py LANG) and ship a js/i18n-<code>.js pack.
  // Any key a pack does not have yet falls back to English, so a half-translated language still works.
  const LANGS = [
    { code: 'hi', tag: 'हि', name: 'हिन्दी',  english: 'Hindi',   locale: 'hi-IN', font: 'Noto Sans Devanagari' },
    { code: 'en', tag: 'EN', name: 'English', english: 'English', locale: 'en-IN' },
    { code: 'te', tag: 'తె', name: 'తెలుగు',  english: 'Telugu',  locale: 'te-IN', font: 'Noto Sans Telugu' },
    { code: 'ta', tag: 'த',  name: 'தமிழ்',   english: 'Tamil',   locale: 'ta-IN', font: 'Noto Sans Tamil' },
    { code: 'kn', tag: 'ಕ',  name: 'ಕನ್ನಡ',   english: 'Kannada', locale: 'kn-IN', font: 'Noto Sans Kannada' },
  ];
  const CODES = LANGS.map((l) => l.code);
  for (const c of CODES) DICT[c] = DICT[c] || {};
  const meta = (c) => LANGS.find((l) => l.code === c) || LANGS[0];

  // Telugu / Tamil / Kannada need their own font on phones and PCs that do not ship one. Loaded only when that language is chosen.
  const fontsLoaded = new Set();
  function loadFont(m) {
    if (!m.font || fontsLoaded.has(m.font) || !document.head) return;
    fontsLoaded.add(m.font);
    const l = document.createElement('link');
    l.rel = 'stylesheet';
    l.href = 'https://fonts.googleapis.com/css2?family=' + m.font.replace(/ /g, '+') + ':wght@400;500;600;700&display=swap';
    document.head.appendChild(l);
    const st = document.createElement('style');
    st.textContent = `html[lang="${m.code}"] body, html[lang="${m.code}"] button, html[lang="${m.code}"] input, html[lang="${m.code}"] select, html[lang="${m.code}"] textarea { font-family: 'Inter', '${m.font}', system-ui, sans-serif; }`;
    document.head.appendChild(st);
  }

  // The Telugu / Tamil / Kannada text lives in its own file (js/i18n-<code>.js, about 11 KB zipped each), not in every page:
  //  * the chosen language is also kept in a cookie (dd_lang); the server then adds that file to the page right after i18n.js,
  //    so the words are in place before any page script runs;
  //  * the first time a user picks one of these languages the file is fetched and the page reloads once to draw itself in it.
  const PACKS = ['te', 'ta', 'kn'];
  const packUrl = (c) => (document.currentScript && document.currentScript.src ? document.currentScript.src.replace(/i18n\.js(\?.*)?$/, '') : '/static/dashboard/js/') + 'i18n-' + c + '.js';
  const PACK_URL = {};
  for (const c of PACKS) PACK_URL[c] = packUrl(c);
  // "Is the full pack in the page?" Do NOT test for "has any words": auth.js adds two login sentences to every language, so a language
  // looked loaded when it was not and the page stayed English. Every real pack has nav_overview.
  const hasPack = (c) => !PACKS.includes(c) || DICT[c].nav_overview !== undefined;
  function loadPack(c, done) {
    const el = document.createElement('script');
    el.src = PACK_URL[c];
    el.onload = () => { if (done) done(); };
    el.onerror = () => { try { sessionStorage.removeItem('dd_pack_' + c); } catch (e) { /* ignore */ } };
    document.head.appendChild(el);
  }
  function ensurePack(c) {
    try { document.cookie = 'dd_lang=' + c + '; path=/; max-age=31536000; SameSite=Lax'; } catch (e) { /* cookies blocked */ }
    if (!PACKS.includes(c)) return;
    if (hasPack(c)) { try { sessionStorage.removeItem('dd_pack_' + c); } catch (e) { /* ignore */ } return; }   // already in the page
    let tried = false;
    try { tried = !!sessionStorage.getItem('dd_pack_' + c); sessionStorage.setItem('dd_pack_' + c, '1'); } catch (e) { /* ignore */ }
    if (tried) return;                                                          // reloaded once already: never loop, English fills the gaps
    loadPack(c, () => location.reload());
  }
  // The person's other chosen language is fetched quietly in the background, so switching to it later is instant (no reload).
  function preloadPacks() {
    for (const c of allowed()) if (PACKS.includes(c) && !hasPack(c)) loadPack(c);
  }

  let lang = 'hi';
  const listeners = [];
  function setLang(v) {
    lang = CODES.includes(v) ? v : 'hi';
    const m = meta(lang);
    if (document.documentElement) document.documentElement.lang = lang;
    loadFont(m);
    ensurePack(lang);
    listeners.forEach((fn) => { try { fn(lang); } catch (e) { /* a listener must never break the page */ } });
  }
  function t(key, p = {}) {
    const d = DICT[lang];
    const k = p.n === 1 && d[key + '_one'] ? key + '_one' : key;
    return (d[k] ?? DICT.en[k] ?? key).replace(/\{(\w+)\}/g, (_, name) => p[name] ?? '');
  }
  // other files (i18n-features.js, i18n-te.js ...) add their own words: I18N.add({ en: {...}, hi: {...}, te: {...} })
  function add(more) { for (const l of Object.keys(more)) if (CODES.includes(l)) Object.assign(DICT[l], more[l] || {}); }
  // the language buttons (same markup everywhere): <button id="hi">हिन्दी</button> ...
  // The languages this person picked after sign-up (saved as dd_langs at sign-in). Nothing saved = all five.
  function allowed() {
    try {
      const a = JSON.parse(localStorage.getItem('dd_langs') || 'null');
      if (Array.isArray(a) && a.length) return a.filter((c) => CODES.includes(c));
    } catch (e) { /* private mode: all languages */ }
    return CODES;
  }
  // The switcher offers only those languages, and shows nothing when there is only one (nothing to switch to).
  const switcher = () => {
    const a = allowed();
    if (a.length < 2) return '';
    return LANGS.filter((l) => a.includes(l.code)).map((l) => `<button id="${l.code}" type="button" lang="${l.code}" title="${l.name}" aria-label="${l.name}">${l.code === 'en' || l.code === 'hi' ? l.name : l.tag}</button>`).join('');
  };
  window.I18N = {
    t, add, LANGS, codes: CODES, meta, switcher, allowed,
    get lang() { return lang; }, set lang(v) { setLang(v); },
    get locale() { return meta(lang).locale; },
    next() { const a = CODES.filter((c) => allowed().includes(c)); return a.length < 2 ? lang : a[(a.indexOf(lang) + 1) % a.length]; },   // cycles only through the languages this person picked
    onChange(fn) { listeners.push(fn); },
    has(c) { return CODES.includes(c); },
    dict(c) { return DICT[c]; },   // dev helper (tools/i18n_check.py)
    missing(c) { return Object.keys(DICT.en).filter((k) => !(k in DICT[c])); },   // dev helper: I18N.missing('te') in the console
  };
  if (typeof addEventListener === 'function') addEventListener('load', () => setTimeout(preloadPacks, 400));
})();
