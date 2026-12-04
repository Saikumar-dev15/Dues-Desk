// Clip Path Reveal.
// An element appears because its clip-path opens (a wipe, a rise, a growing circle), not because it fades in.
//
//   <div data-reveal="wipe">                          opens left to right
//   <div data-reveal="rise" data-reveal-delay="90">   opens bottom to top, after 90 ms
//   <div data-reveal="circle" data-reveal-from="100% 100%">   a circle growing from the bottom-right corner
//
// A MutationObserver watches the page: any element with data-reveal that is added (including the ones app.js draws with innerHTML)
// plays once. You can also call it yourself:  ClipReveal.play(el, { kind: 'circle', from: '50% 50%', delay: 0, duration: 600 })
//
// The Web Animations API is used with fill: 'backwards': the start shape is held during the delay, and when the animation ends
// the clip-path is simply gone, so box-shadows and focus rings are never cut off afterwards.
(() => {
  'use strict';
  const PAD = 30;  // px of "room" left open on the sides that are not being wiped, so a slip's shadow is not clipped while it opens
  const open = `inset(-${PAD}px -${PAD}px -${PAD}px -${PAD}px)`;
  const SHAPES = {
    wipe: [`inset(-${PAD}px 100% -${PAD}px -${PAD}px)`, open],   // right edge sweeps from the left
    rise: [`inset(100% -${PAD}px -${PAD}px -${PAD}px)`, open],   // top edge sweeps up from the bottom
  };
  const MS = { wipe: 560, rise: 620, circle: 720 };
  const EASE = 'cubic-bezier(.2, .75, .2, 1)';
  const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

  function play(el, o = {}) {
    if (!el || !el.animate || reduced()) return null;
    const d = el.dataset, kind = o.kind || d.reveal || 'wipe';
    const from = o.from || d.revealFrom || '50% 50%';
    const delay = Number(o.delay ?? d.revealDelay ?? 0);
    const duration = Number(o.duration ?? d.revealDuration ?? MS[kind] ?? 600);
    const [a, b] = kind === 'circle' ? [`circle(0% at ${from})`, `circle(150% at ${from})`] : (SHAPES[kind] || SHAPES.wipe);
    return el.animate([{ clipPath: a }, { clipPath: b }], { duration, delay, easing: o.easing || EASE, fill: 'backwards' });
  }

  // play every not-yet-played [data-reveal] inside (or equal to) root
  function scan(root) {
    if (root.nodeType !== 1) return;
    const list = root.matches('[data-reveal]') ? [root] : [];
    list.push(...root.querySelectorAll('[data-reveal]'));
    for (const el of list) { if (el.dataset.revealed) continue; el.dataset.revealed = '1'; play(el); }
  }

  // Circle page transition: the new page opens as a circle growing from `origin` (View Transitions API).
  // `update` changes the page (it may be async). Browsers without the API just run update().
  async function circleTransition(origin, update, duration = 700) {
    if (!document.startViewTransition || reduced()) return update();
    const r = origin.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));  // far enough to reach the farthest corner
    const vt = document.startViewTransition(update);
    try {
      await vt.ready;
      document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
        { duration, easing: EASE, pseudoElement: '::view-transition-new(root)' });
    } catch { /* transition was skipped: the page is already updated */ }
    return vt.finished.catch(() => {});
  }

  new MutationObserver((muts) => { for (const m of muts) m.addedNodes.forEach(scan); }).observe(document.documentElement, { childList: true, subtree: true });
  scan(document.body);  // the static elements already in index.html (header)

  window.ClipReveal = { play, scan, circleTransition };
})();
