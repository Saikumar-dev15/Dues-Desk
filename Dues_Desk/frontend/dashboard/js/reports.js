// Reports page: billed vs collected over a week / month / year, outstanding by buyer, and statements you can save as PDF.
// Data: /api/reports?range=... (all numbers come from your invoices; an empty account shows zeros, not sample charts).
(() => {
  'use strict';
  const { t, $, esc, api, inr, inr2, loc, toast, I, onRender, applyStatic } = Shell;

  const SVG = {
    in: '<svg viewBox="0 0 24 24"><path d="M12 5v12m0 0-5-5m5 5 5-5"/></svg>',
    out: '<svg viewBox="0 0 24 24"><path d="M7 17 17 7M9 7h8v8"/></svg>',
    clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
    pie: '<svg viewBox="0 0 24 24"><path d="M12 3a9 9 0 1 0 9 9h-9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/></svg>',
    doc: '<svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h7"/></svg>',
    down: '<svg viewBox="0 0 24 24"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/></svg>',
  };
  const PAL = () => ['#F26A3A', document.documentElement.dataset.theme === 'dark' ? '#EDEDEF' : '#2B2B30', '#F4B400', '#4E7BFF', '#1FA463'];   // orange, white (dark on the light theme), yellow, blue, green

  let R = null, range = 'month';

  const short = (n) => (n >= 1e7 ? +(n / 1e7).toFixed(1) + 'Cr' : n >= 1e5 ? +(n / 1e5).toFixed(1) + 'L' : n >= 1e3 ? +(n / 1e3).toFixed(1) + 'k' : String(Math.round(n)));
  const nice = (max) => { if (max <= 0) return 1000; const p = 10 ** Math.floor(Math.log10(max)), f = max / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p; };
  const lab = (key, o) => new Intl.DateTimeFormat(loc(), o).format(new Date(key.length === 7 ? key + '-01T00:00:00' : key + 'T00:00:00'));
  const label = (key) => (range === 'year' ? lab(key, { month: 'short' }) : range === 'week' ? lab(key, { weekday: 'short', day: 'numeric' }) : lab(key, { month: 'short', day: 'numeric' }));
  const longLabel = (key) => (range === 'year' ? lab(key, { month: 'long', year: 'numeric' }) : lab(key, { day: 'numeric', month: 'short', year: 'numeric' }));

  // ---------- numbers ----------
  function renderStats() {
    const s = R.stats;
    const chip = (c, fallback) => (c == null ? fallback : `<span class="chg ${c < 0 ? 'down' : ''}">${c < 0 ? '↓' : '↑'} ${Math.abs(c)}%</span>${t('rep_vs')}`);
    const card = (cls, ico, name, val, sub) => `<article class="inv-stat ${cls}"><header><span class="inv-ico">${ico}</span><span>${esc(name)}</span></header><b class="val">${val}</b><small>${sub}</small></article>`;
    $('#stats').innerHTML =
      card('s-green', SVG.in, t('rep_billed'), inr(s.billed.value), chip(s.billed.change, t('rep_this_period'))) +
      card('s-green', SVG.out, t('rep_collected'), inr(s.collected.value), chip(s.collected.change, t('rep_this_period'))) +
      card('s-amber', SVG.clock, t('rep_outstanding'), inr(s.outstanding.value), t('inv_count', { n: s.outstanding.count })) +
      card('s-amber', SVG.pie, t('rep_rate'), s.rate == null ? '—' : s.rate + '%', t(s.rate == null ? 'rep_nothing' : 'rep_rate_sub'));
  }

  // ---------- line chart ----------
  const W = 640, H = 300, L = 46, Rr = 14, T = 14, B = 34, iw = W - L - Rr, ih = H - T - B;

  function curve(pts) {   // smooth line through the points (Catmull-Rom -> Bezier), never dipping below the zero line
    if (pts.length < 2) return '';
    let d = `M${pts[0][0]},${pts[0][1]}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
      const c = (y) => Math.min(T + ih, Math.max(T, y));
      d += ` C${p1[0] + (p2[0] - p0[0]) / 6},${c(p1[1] + (p2[1] - p0[1]) / 6)} ${p2[0] - (p3[0] - p1[0]) / 6},${c(p2[1] - (p3[1] - p1[1]) / 6)} ${p2[0]},${p2[1]}`;
    }
    return d;
  }

  function renderChart() {
    const s = R.series, top = nice(Math.max(...s.map((x) => Math.max(x.billed, x.collected)), 0));
    const X = (i) => L + (s.length < 2 ? iw / 2 : (i / (s.length - 1)) * iw), Y = (v) => T + ih - (v / top) * ih;
    const bp = s.map((x, i) => [X(i), Y(x.billed)]), cp = s.map((x, i) => [X(i), Y(x.collected)]);
    const grid = [0, 1, 2, 3, 4].map((k) => { const v = (top / 4) * k, y = Y(v); return `<line x1="${L}" x2="${W - Rr}" y1="${y}" y2="${y}" class="gl"/><text x="${L - 8}" y="${y + 4}" text-anchor="end" class="ax">${short(v)}</text>`; }).join('');
    const every = range === 'month' ? 4 : 1;
    const xs = s.map((x, i) => (i % every === 0 ? `<text x="${X(i)}" y="${H - 10}" text-anchor="middle" class="ax">${esc(label(x.key))}</text>` : '')).join('');
    const empty = !s.some((x) => x.billed || x.collected);
    $('#chart').innerHTML = `
      <div class="ch-head"><div><h3>${t('rep_chart')}</h3><p class="card-sub">${t('rep_hover')}</p></div>
        <div class="legend"><span><i style="background:${PAL()[0]}"></i>${t('rep_billed')}</span><span><i style="background:${PAL()[1]}"></i>${t('rep_collected')}</span></div></div>
      <div class="ch-wrap" id="chWrap"><svg viewBox="0 0 ${W} ${H}" id="chSvg" role="img" aria-label="${esc(t('rep_chart'))}">
        <defs><linearGradient id="gA" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${PAL()[0]}" stop-opacity=".38"/><stop offset="1" stop-color="${PAL()[0]}" stop-opacity="0"/></linearGradient></defs>
        ${grid}${xs}
        ${bp.length > 1 ? `<path d="${curve(bp)} L${bp[bp.length - 1][0]},${T + ih} L${bp[0][0]},${T + ih}Z" fill="url(#gA)"/>` : ''}
        <path d="${curve(bp)}" class="ln" stroke="${PAL()[0]}"/><path d="${curve(cp)}" class="ln" stroke="${PAL()[1]}"/>
        <g id="hv" hidden><line id="hvl" y1="${T}" y2="${T + ih}" class="hl"/><circle id="hd1" r="5" fill="var(--surface)" stroke="${PAL()[0]}" stroke-width="2.5"/><circle id="hd2" r="5" fill="var(--surface)" stroke="${PAL()[1]}" stroke-width="2.5"/></g>
        <rect x="${L}" y="${T}" width="${iw}" height="${ih}" fill="transparent" id="chHit"/></svg>
        <div class="tip" id="tip" hidden></div>${empty ? `<p class="ch-empty">${t('rep_chart_empty')}</p>` : ''}</div>`;

    const hit = $('#chHit'), svg = $('#chSvg'), tip = $('#tip'), hv = $('#hv');
    const move = (e) => {
      const r = svg.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(s.length - 1, Math.round(((x - L) / iw) * (s.length - 1)))), d = s[i];
      hv.hidden = false; $('#hvl').setAttribute('x1', X(i)); $('#hvl').setAttribute('x2', X(i));
      $('#hd1').setAttribute('cx', X(i)); $('#hd1').setAttribute('cy', Y(d.billed)); $('#hd2').setAttribute('cx', X(i)); $('#hd2').setAttribute('cy', Y(d.collected));
      tip.innerHTML = `<b>${esc(longLabel(d.key))}</b><span><i style="background:${PAL()[0]}"></i>${t('rep_billed')}<em>${inr(d.billed)}</em></span><span><i style="background:${PAL()[1]}"></i>${t('rep_collected')}<em>${inr(d.collected)}</em></span>`;
      tip.hidden = false;
      const px = (X(i) / W) * r.width, w = tip.offsetWidth;
      tip.style.left = Math.max(4, Math.min(r.width - w - 4, px - w / 2)) + 'px'; tip.style.top = '8px';
    };
    hit.addEventListener('pointermove', move); hit.addEventListener('pointerdown', move);
    hit.addEventListener('pointerleave', () => { hv.hidden = true; tip.hidden = true; });
  }

  // ---------- donut ----------
  function renderDonut() {
    const o = R.owed, r = 70, c = 2 * Math.PI * r;
    let acc = 0;
    const seg = o.total ? o.parts.map((p, i) => { const len = (p.amount / o.total) * c, s = `<circle r="${r}" cx="100" cy="100" fill="none" stroke="${PAL()[i % 5]}" stroke-width="26" stroke-dasharray="${Math.max(0, len - 2)} ${c}" stroke-dashoffset="${-acc}" transform="rotate(-90 100 100)"/>`; acc += len; return s; }).join('') : '';
    $('#donut').innerHTML = `<h3>${t('rep_by_buyer')}</h3>
      <div class="donut"><svg viewBox="0 0 200 200" role="img" aria-label="${esc(t('rep_by_buyer'))}"><circle r="${r}" cx="100" cy="100" fill="none" stroke="var(--surface-2)" stroke-width="26"/>${seg}</svg>
        <div class="donut-c"><small>${t('rep_total_owed')}</small><b>${inr(o.total)}</b><small>${t('rep_now')}</small></div></div>
      ${o.parts.length ? `<ul class="dl">${o.parts.map((p, i) => `<li><i style="background:${PAL()[i % 5]}"></i><span class="dn">${esc(p.buyer || t('rep_others'))}</span><span class="db"><em style="width:${p.share}%;background:${PAL()[i % 5]}"></em></span><b>${p.share}%</b></li>`).join('')}</ul>` : `<p class="empty-note">${t('rep_none_owed')}</p>`}`;
  }

  // ---------- statements ----------
  const stTitle = (s) => (s.kind === 'month' ? t('stm_month', { month: lab(s.month, { month: 'long', year: 'numeric' }) }) : s.kind === 'ledger' ? t('stm_ledger') : t('stm_tax', { year: s.year }));
  const stSub = (s) => (s.kind === 'month' ? t('stm_month_sub', { n: s.count, amount: inr(s.total) }) : s.kind === 'ledger' ? t('stm_ledger_sub', { n: s.count, amount: inr(s.total) }) : t('stm_tax_sub', { n: s.count }));
  function renderStatements() {
    $('#statements').innerHTML = `<div class="card-head"><h2>${t('rep_statements')}</h2><span class="muted">${t('rep_pdf')}</span></div>
      <div class="stm-grid">${R.statements.map((s) => `<div class="stm"><span class="stm-ico">${SVG.doc}</span><span class="stm-t"><b>${esc(stTitle(s))}</b><small>${esc(stSub(s))}</small></span>
        <button class="icon-btn" data-st="${s.id}" ${s.count ? '' : 'disabled'} aria-label="${esc(t('inv_download') + ' ' + stTitle(s))}" title="${esc(s.count ? t('inv_download') : t('stm_empty'))}">${SVG.down}</button></div>`).join('')}</div>`;
  }

  function statementHtml(s) {
    const shop = Shell.shop(), st = (v) => t('ist_' + v);
    const rows = s.kind === 'tax'
      ? `<tr><th>${t('stm_c_month')}</th><th class="r">${t('stm_c_inv')}</th><th class="r">${t('stm_c_tax')}</th><th class="r">${t('inv_total')}</th></tr>` + s.rows.map((r) => `<tr><td>${esc(lab(r.month, { month: 'long', year: 'numeric' }))}</td><td class="r">${r.count}</td><td class="r">${inr2(r.tax)}</td><td class="r">${inr2(r.total)}</td></tr>`).join('')
      : `<tr><th>${t('act_c_id')}</th><th>${t('inv_f_buyer')}</th><th>${t('inv_issued')}</th><th>${t('inv_dueL')}</th><th class="r">${t('inv_amount')}</th><th>${t('act_c_status')}</th></tr>` +
        s.rows.map((r) => `<tr><td>${esc(r.number)}</td><td>${esc(r.buyer)}</td><td>${esc(lab(r.issued, { day: 'numeric', month: 'short', year: 'numeric' }))}</td><td>${esc(lab(r.due, { day: 'numeric', month: 'short', year: 'numeric' }))}</td><td class="r">${inr2(r.total)}</td><td>${esc(st(r.status))}</td></tr>`).join('');
    const totalRow = s.kind === 'tax' ? `<tr class="tot"><td>${t('inv_total')}</td><td class="r">${s.rows.reduce((a, r) => a + r.count, 0)}</td><td class="r">${inr2(s.rows.reduce((a, r) => a + r.tax, 0))}</td><td class="r">${inr2(s.total)}</td></tr>`
      : `<tr class="tot"><td colspan="4">${t('inv_total')}</td><td class="r">${inr2(s.total)}</td><td></td></tr>`;
    return `<!doctype html><html lang="${I18N.lang}"><head><meta charset="utf-8"><title>${esc(stTitle(s))}</title><style>
      @page { margin: 14mm; } body { margin: 0; font: 13px/1.5 Inter, 'Noto Sans Devanagari', system-ui, -apple-system, 'Segoe UI', sans-serif; color: #121214; }
      h1 { font-size: 22px; margin: 0 0 2px; } p { margin: 0; color: #666; } table { width: 100%; border-collapse: collapse; margin-top: 18px; }
      th { text-align: left; font-size: 11px; letter-spacing: .05em; color: #777; padding: 8px 6px; border-bottom: 1px solid #ccc; text-transform: uppercase; } td { padding: 9px 6px; border-bottom: 1px solid #eee; } .r { text-align: right; }
      .tot td { font-weight: 700; border-top: 2px solid #121214; border-bottom: 0; } .head { display: flex; justify-content: space-between; align-items: flex-start; }</style></head><body>
      <div class="head"><div><h1>${esc(stTitle(s))}</h1><p>${esc(shop)} · Dues Desk</p></div><p>${esc(lab(R.today, { day: 'numeric', month: 'long', year: 'numeric' }))}</p></div>
      <table>${rows}${totalRow}</table></body></html>`;
  }

  function exportCsv() {
    const head = range === 'year' ? t('rep_c_month') : t('rep_c_date');
    Shell.downloadCsv(`dues-desk-report-${range}.csv`, [[head, t('rep_billed'), t('rep_collected')]].concat(R.series.map((x) => [x.key, x.billed, x.collected])));
  }

  function render() {
    if (!R) return;
    $('#range').querySelectorAll('[data-r]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.r === range));
    renderStats(); renderChart(); renderDonut(); renderStatements();
  }
  onRender(render);
  new MutationObserver(render).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });   // redraw when the theme changes

  $('#range').addEventListener('click', (e) => { const b = e.target.closest('[data-r]'); if (b && b.dataset.r !== range) { range = b.dataset.r; load(); } });
  $('#export').onclick = () => R && exportCsv();
  $('#statements').addEventListener('click', (e) => { const b = e.target.closest('[data-st]'); const s = b && R.statements.find((x) => x.id === b.dataset.st); if (s) Shell.printHtml(stTitle(s), statementHtml(s)); });

  async function load() { try { R = await api('/api/reports?range=' + range); render(); } catch { toast(t('err')); } }
  applyStatic(); load();
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
