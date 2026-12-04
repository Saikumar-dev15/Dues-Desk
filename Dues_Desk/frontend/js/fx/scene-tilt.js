// Scene tilt: on desktop the 3D ledger deck leans a few degrees towards your mouse.
// This file only writes two numbers (--px, --py, from -1 to 1) on .layout; scene.css turns them into rotateY / rotateX.
// It does nothing on touch screens or when the user asked the system for reduced motion.
(() => {
  'use strict';
  const root = document.querySelector('.layout');
  if (!root || !matchMedia('(hover: hover) and (pointer: fine)').matches) return;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');

  let tx = 0, ty = 0, cx = 0, cy = 0, raf = 0;
  function step() {   // ease the current value towards the target, and stop the loop once it has settled
    cx += (tx - cx) * 0.08; cy += (ty - cy) * 0.08;
    root.style.setProperty('--px', cx.toFixed(3)); root.style.setProperty('--py', cy.toFixed(3));
    raf = Math.abs(tx - cx) + Math.abs(ty - cy) > 0.002 ? requestAnimationFrame(step) : 0;
  }
  addEventListener('pointermove', (e) => {
    if (e.pointerType !== 'mouse' || reduced.matches) return;
    tx = (e.clientX / innerWidth - 0.5) * 2; ty = (e.clientY / innerHeight - 0.5) * 2;
    if (!raf) raf = requestAnimationFrame(step);
  }, { passive: true });
})();
