# Dues Desk frontend

Plain HTML + CSS + JavaScript, no build step. FastAPI serves this folder: `/` is `index.html`, and `/static/...` maps to this folder.

```
frontend/
  index.html            page structure (same element ids the voice logic uses)
  css/
    base.css            colour tokens, layout, the flat components
    scene.css           the 3D look: perspective floor, slips with thickness, tilted ledger, the orb sphere + orbit ring
    effects.css         styles for Genie Scroll and the circle page transition
  js/
    app.js              voice logic (microphone, VAD, Sarvam, conversation loop) + draw()
    fx/
      genie-scroll.js   technique 1: rows squeeze into the mic orb as you scroll
      clip-reveal.js    technique 2: things appear by opening a clip-path
      scene-tilt.js     desktop: the ledger leans towards the mouse
```

## Why no framework / WebGL
The page is a voice terminal where audio timing matters, and your users are on ordinary phones.
CSS 3D (perspective + rotate) gives the depth with no download and no GPU load. A build step (React/Vite) or Three.js would add weight and risk without making this screen better.

## Technique 1: Genie Scroll (`js/fx/genie-scroll.js`)
Each ledger row is `<li data-genie><div class="g">...</div></li>`. The `li` never moves; JS measures it, then transforms the inner `.g`.
Rows whose centre enters the "genie zone" above the orb get: narrower (scaleX), squashed (scaleY), pulled sideways to the orb (translateX with an e^2.2 curve, which bends the funnel late), folded back in 3D (rotateX), bottom edge tapered (clip-path polygon) and faded out near the orb.
Tuning: `ZONE` at the top of the file (how far above the orb the squeeze starts), `--dock-room` in `base.css` (free space under the last row).

## Technique 2: Clip Path Reveal (`js/fx/clip-reveal.js`)
Add `data-reveal="wipe | rise | circle"` to any element (optional `data-reveal-delay="120"`, `data-reveal-from="100% 100%"`). It plays once when inserted.
Used for: page-load sequence (header, totals, ledger slips), each entry field when you speak it, the reminder bubble, a changed total, and the language switch (a circle growing out of the button, via the View Transitions API).

## Accessibility
`prefers-reduced-motion` turns off genie, tilt, reveals and the orbit spin. Keyboard focus rings are unchanged.
