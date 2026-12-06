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

  let lang = 'hi';
  function t(key, p = {}) {
    const d = DICT[lang];
    const k = p.n === 1 && d[key + '_one'] ? key + '_one' : key;
    return (d[k] ?? DICT.en[k] ?? key).replace(/\{(\w+)\}/g, (_, name) => p[name] ?? '');
  }
  // other files (i18n-features.js) add their own words: I18N.add({ en: {...}, hi: {...} })
  function add(more) { for (const l of ['en', 'hi']) Object.assign(DICT[l], more[l] || {}); }
  window.I18N = { t, add, get lang() { return lang; }, set lang(v) { lang = v === 'en' ? 'en' : 'hi'; } };
})();
