// Personal look-and-feel settings. Loaded in the <head> of every dashboard page, BEFORE the page is painted,
// so the chosen accent colour and the motion setting never flash the wrong value.
//
//   dd_accent  orange (default) | blue | green | purple | pink | teal | graphite   -> <html data-accent="...">
//   dd_motion  'on' | 'off'  (never set = follow the system's "reduce motion")       -> <html data-motion="on|off">
//   dd_prefs   {tz, weekStart, currency}  from Settings > General                    -> window.DDPrefs.get()
//
// Motion: with data-motion="on" the page plays a short opening animation (full on the first page of a visit, a light
// fade on later pages). With data-motion="off" every animation and transition on the site is switched off (settings.css).
(function () {
  'use strict';
  var d = document.documentElement;
  var ACCENTS = ['orange', 'blue', 'green', 'purple', 'pink', 'teal', 'graphite'];
  function ls(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function put(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode: lives until the tab closes */ } }

  var accent = ls('dd_accent');
  if (accent && accent !== 'orange' && ACCENTS.indexOf(accent) > -1) d.setAttribute('data-accent', accent);

  var sys = false;
  try { sys = matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { /* old browser */ }
  var saved = ls('dd_motion');
  var off = saved === 'off' || (saved !== 'on' && sys);
  d.setAttribute('data-motion', off ? 'off' : 'on');

  if (!off) {
    var first = true;
    try { first = !sessionStorage.getItem('dd_intro'); sessionStorage.setItem('dd_intro', '1'); } catch (e) { /* treat as first */ }
    d.setAttribute('data-intro', first ? 'full' : 'soft');
    d.setAttribute('data-entering', '');
    setTimeout(function () { d.removeAttribute('data-entering'); }, first ? 2600 : 900);
    // number the cards so they come in one after another
    document.addEventListener('DOMContentLoaded', function () {
      var n = 0;
      [].forEach.call(document.querySelectorAll('.card'), function (c) { c.style.setProperty('--i', Math.min(n++, 9)); });
    });
  }

  function zone() { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'; } catch (e) { return 'Asia/Kolkata'; } }
  function read() {
    var p = {}; try { p = JSON.parse(ls('dd_prefs') || '{}') || {}; } catch (e) { p = {}; }
    return { tz: p.tz || zone(), weekStart: ['mon', 'sun', 'sat'].indexOf(p.weekStart) > -1 ? p.weekStart : 'mon', currency: 'INR' };
  }

  window.DDPrefs = {
    accents: ACCENTS,
    get: read,
    set: function (o) { var n = Object.assign(read(), o || {}); put('dd_prefs', JSON.stringify(n)); return n; },
    accent: function () { return d.getAttribute('data-accent') || 'orange'; },
    setAccent: function (a) {
      if (ACCENTS.indexOf(a) < 0) return;
      if (a === 'orange') d.removeAttribute('data-accent'); else d.setAttribute('data-accent', a);
      put('dd_accent', a);
    },
    motionOff: function () { return d.getAttribute('data-motion') === 'off'; },
    setMotionOff: function (v) {
      put('dd_motion', v ? 'off' : 'on');
      d.setAttribute('data-motion', v ? 'off' : 'on');
      if (v) { d.removeAttribute('data-entering'); }
    },
    weekStartIndex: function () { return { sun: 0, mon: 1, sat: 6 }[read().weekStart]; },   // JS getDay() number of the first weekday
  };
})();
