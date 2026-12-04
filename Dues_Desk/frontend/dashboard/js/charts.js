// Weekly bar chart as plain inline SVG: no library, scales with its card, follows the light/dark theme through CSS variables.
// Bars for weeks that are already late are hatched orange; upcoming weeks are solid ink. A week with nothing due is a thin stub.
(() => {
  'use strict';
  const W = 400, H = 290, PAD = { l: 38, r: 4, t: 10, b: 30 };

  // 0, step, 2*step ... up to a round maximum, with at most about 4 grid lines
  function scale(maxValue) {
    if (maxValue <= 0) return { max: 4, step: 1 };
    const raw = maxValue / 4, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    return { max: Math.ceil(maxValue / step) * step, step };
  }

  // 12000 -> 12k, 150000 -> 1.5L (lakh, the way people in India read money)
  function short(n) {
    if (n >= 1e5) return `${+(n / 1e5).toFixed(1)}L`;
    if (n >= 1e3) return `${+(n / 1e3).toFixed(1)}k`;
    return String(n);
  }

  // weeks: [{ amount, count, overdue, label, tip }]
  function bars(weeks) {
    const { max, step } = scale(Math.max(0, ...weeks.map((w) => w.amount)));
    const pw = W - PAD.l - PAD.r, ph = H - PAD.t - PAD.b, slot = pw / weeks.length, bw = Math.min(30, slot * 0.58);
    const y = (v) => PAD.t + ph - (v / max) * ph;

    let grid = '';
    for (let v = 0; v <= max + 1e-9; v += step) {
      grid += `<line class="c-grid" x1="${PAD.l}" x2="${W - PAD.r}" y1="${y(v)}" y2="${y(v)}"/><text class="c-axis" x="${PAD.l - 8}" y="${y(v) + 3.5}" text-anchor="end">${short(v)}</text>`;
    }
    const cols = weeks.map((w, i) => {
      const x = PAD.l + slot * i + (slot - bw) / 2, top = y(w.amount), h = Math.max(w.amount ? 4 : 3, PAD.t + ph - top);
      const cls = !w.amount ? 'c-empty' : w.overdue ? 'c-late' : 'c-up';
      return `<g><title>${w.tip}</title><rect class="${cls}" x="${x.toFixed(1)}" y="${(PAD.t + ph - h).toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" rx="7"/>` +
             `<text class="c-axis" x="${(x + bw / 2).toFixed(1)}" y="${H - 9}" text-anchor="middle">${w.label}</text></g>`;
    }).join('');

    return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img" aria-label="Dues by week">` +
      `<defs><pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="7" height="7" class="hatch-bg"/><line x1="0" y1="0" x2="0" y2="7" class="hatch-line"/></pattern></defs>` +
      grid + cols + '</svg>';
  }

  window.Charts = { bars };
})();
