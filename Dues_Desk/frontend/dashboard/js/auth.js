// Runs on every dashboard page. If the visitor is logged in it keeps their saved language in sync and makes the log-out button really
// log out (server session ended, back to /login). If not, it shows a small "Log in" link; the demo keeps working as before.
(() => {
  'use strict';
  const LABEL = { en: 'Log in', hi: 'लॉग इन', te: 'లాగిన్', ta: 'உள்நுழை', kn: 'ಲಾಗಿನ್' };
  let me = null;
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };

  async function load() {
    let info = {};
    try { info = await (await fetch('/api/auth/me')).json(); } catch { info = {}; }
    me = info.user || null;
    window.DDUser = me;
    if (me) {
      // the dashboard offers only the languages this person picked; if the saved ones differ, redraw once with the right ones
      const langs = me.languages || [];
      if (langs.length) {
        const same = JSON.stringify(langs) === store.get('dd_langs') && langs.includes(I18N.lang);
        if (!same) {
          store.set('dd_langs', JSON.stringify(langs));
          if (!langs.includes(I18N.lang)) store.set('dd_lang', langs[0]);
          location.reload();
          return;
        }
      }
      loggedInWording();
    } else { addLink(); }
  }
  // two lines in Settings / Account say "there is no sign-in yet"; once someone is signed in they must say the opposite
  function loggedInWording() {
    I18N.add({
      en: { sc_logout_d: 'Signs you out on this browser. Your data stays saved in your account.', acc_nologin: 'You are signed in on this device with your mobile number.' },
      hi: { sc_logout_d: 'इस ब्राउज़र से साइन आउट करता है। आपका डेटा आपके खाते में सेव रहता है।', acc_nologin: 'आप इस डिवाइस पर अपने मोबाइल नंबर से साइन इन हैं।' },
      te: { sc_logout_d: 'ఈ బ్రౌజర్ నుండి సైన్ అవుట్ చేస్తుంది. మీ డేటా మీ ఖాతాలో సేవ్ గా ఉంటుంది.', acc_nologin: 'మీరు ఈ పరికరంలో మీ మొబైల్ నంబర్‌తో సైన్ ఇన్ అయ్యారు.' },
      ta: { sc_logout_d: 'இந்த உலாவியிலிருந்து வெளியேற்றும். உங்கள் தரவு உங்கள் கணக்கில் சேமிக்கப்பட்டே இருக்கும்.', acc_nologin: 'இந்தச் சாதனத்தில் உங்கள் மொபைல் எண்ணுடன் உள்நுழைந்துள்ளீர்கள்.' },
      kn: { sc_logout_d: 'ಈ ಬ್ರೌಸರ್‌ನಿಂದ ಸೈನ್ ಔಟ್ ಮಾಡುತ್ತದೆ. ನಿಮ್ಮ ಡೇಟಾ ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಉಳಿಯುತ್ತದೆ.', acc_nologin: 'ನೀವು ಈ ಸಾಧನದಲ್ಲಿ ನಿಮ್ಮ ಮೊಬೈಲ್ ಸಂಖ್ಯೆಯೊಂದಿಗೆ ಸೈನ್ ಇನ್ ಆಗಿದ್ದೀರಿ.' },
    });
    const cur = document.getElementById(I18N.lang);
    if (cur) cur.click();   // the language button re-draws every part of the page with the new wording
  }
  function addLink() {
    const who = document.querySelector('.pill.who');
    if (!who || document.getElementById('authLink')) return;
    const a = document.createElement('a');
    a.id = 'authLink'; a.href = '/login'; a.className = 'auth-link';
    a.style.cssText = 'font-weight:600;font-size:13px;color:var(--accent);padding:0 6px;white-space:nowrap';
    const paint = () => { a.textContent = LABEL[I18N.lang] || LABEL.en; };
    paint(); I18N.onChange(paint);
    who.prepend(a);
  }
  // save the language the user picks to their account (so it follows them to another phone)
  I18N.onChange((lang) => {
    if (!me || me.language === lang) return;
    me.language = lang;
    fetch('/api/auth/me', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ language: lang }) }).catch(() => {});
  });
  // logged in: the rail's log-out button ends the real session (capture phase, so it runs before the old "demo" dialog)
  document.addEventListener('click', async (e) => {
    if (!me || !e.target.closest('#logoutBtn')) return;
    e.stopImmediatePropagation(); e.preventDefault();
    try { await fetch('/api/auth/logout', { method: 'POST' }); } catch { /* go to the login page anyway */ }
    store.set('dd_lang', I18N.lang);
    location.href = '/login';
  }, true);

  const start = () => setTimeout(load, 0);   // after shell.js has drawn the header
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
