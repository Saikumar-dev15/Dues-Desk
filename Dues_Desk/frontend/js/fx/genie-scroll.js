// Genie Scroll.
// Like a window sliding into the macOS Dock: ledger rows that scroll down towards the mic orb get squeezed, bent
// towards it and swallowed. Scroll back up and they unfold again.
//
// Mark a row like this (app.js does it for you):
//   <li data-genie>             <- never moves, we only MEASURE it
//     <div class="g"> ... </div>  <- this wrapper is transformed + clipped
//   </li>
//
// For every row, every frame while scrolling:
//   1. p = how deep the row's centre is inside the "genie zone" (0 = outside, 1 = at the orb)
//   2. e = smoothstep(p)                        an ease so the squeeze starts gently
//   3. scaleX shrinks the row to a sliver, scaleY squashes it a little
//   4. translateX pulls the row sideways to the orb's x. It uses e^2.2, so the row stays straight first and bends late,
//      which is what gives the funnel its curved "genie" outline
//   5. rotateX folds the row away from you (3D) and clip-path tapers its bottom edge, so stacked rows read as one funnel
//   6. the last 28 % fades out, so nothing is left sitting on top of the orb
//
// It listens to scroll in the capture phase, so it works for the page scroll on phones AND the ledger's own scroll box on desktop.
(() => {
  'use strict';
  const ZONE = 270;                       // px above the orb's centre where the squeeze begins
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const clamp01 = (t) => Math.min(1, Math.max(0, t));
  const smooth = (t) => t * t * (3 - 2 * t);

  let rows = [], ox = 0, oy = 0, queued = false;
  const orb = () => document.getElementById('mic');

  function measureOrb() {
    const el = orb(); if (!el) return;
    const r = el.getBoundingClientRect(); ox = r.left + r.width / 2; oy = r.top + r.height / 2;
  }

  function reset(row) {
    row.g.style.transform = row.g.style.clipPath = row.g.style.opacity = '';
    row.li.classList.remove('genie-on'); row.on = false;
  }

  function frame() {
    queued = false;
    if (!rows.length) return;
    measureOrb();
    const boxes = rows.map((r) => r.li.getBoundingClientRect());   // read everything first...
    rows.forEach((row, i) => {                                        // ...then write everything (no layout thrashing)
      const b = boxes[i], yc = b.top + b.height / 2;
      const p = reduced.matches ? 0 : clamp01((yc - (oy - ZONE)) / ZONE);
      if (p === 0) { if (row.on) reset(row); return; }
      const e = smooth(p), cx = b.left + b.width / 2;
      const sx = 1 - 0.9 * e, sy = 1 - 0.5 * e;
      const tx = (ox - cx) * Math.pow(e, 2.2), ty = (oy - yc) * 0.16 * e;
      const taper = 16 * e;
      row.g.style.transform = `perspective(700px) translate3d(${tx.toFixed(1)}px, ${ty.toFixed(1)}px, 0) rotateX(${(-38 * e).toFixed(1)}deg) scale(${sx.toFixed(3)}, ${sy.toFixed(3)})`;
      row.g.style.clipPath = `polygon(0 0, 100% 0, ${(100 - taper).toFixed(1)}% 100%, ${taper.toFixed(1)}% 100%)`;
      row.g.style.opacity = (1 - smooth(clamp01((p - 0.72) / 0.28))).toFixed(3);
      row.li.classList.add('genie-on'); row.on = true;
    });
  }

  function update() { if (!queued) { queued = true; requestAnimationFrame(frame); } }

  function collect() {
    rows = [...document.querySelectorAll('[data-genie]')].map((li) => ({ li, g: li.querySelector(':scope > .g'), on: false })).filter((r) => r.g);
    update();
  }

  document.addEventListener('scroll', update, { passive: true, capture: true });
  addEventListener('resize', update, { passive: true });
  reduced.addEventListener('change', update);
  const cards = document.getElementById('cards');
  if (cards) new MutationObserver(collect).observe(cards, { childList: true });          // app.js redraws the ledger
  if (window.ResizeObserver) new ResizeObserver(update).observe(document.querySelector('.app') || document.body);  // layout shifts without scrolling
  collect();

  window.GenieScroll = { update, collect };
})();
