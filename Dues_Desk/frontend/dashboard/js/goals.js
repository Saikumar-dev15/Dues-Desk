// Goals page: personal things you are saving for (laptop, trip, emergency fund, study fees ...).
// Add money by hand, or switch on auto-save: a share of every invoice you mark as paid, round-ups, or a small weekly amount.
// Dues Desk only keeps the numbers; it never moves real money. Data comes from /api/goals (see dashboard_people.py).
(() => {
  'use strict';
  const { t, $, esc, api, inr, loc, toast, I, onRender, applyStatic, modal } = Shell;

  const TINT = { laptop: '#E8532A', trip: '#2F6BFF', shield: '#12995A', car: '#7B3FE4', gift: '#D6246E', home: '#0C8F9C', phone: '#B7791F', study: '#4338CA', other: '#6B7385' };
  const ICONS = Object.keys(TINT);
  const IDEAS = [['laptop', 60000], ['shield', 50000], ['trip', 20000], ['study', 25000], ['phone', 15000], ['gift', 5000]];   // starting points, all editable
  const CIRC = 2 * Math.PI * 46;

  let G = null;
  const get = (id) => (G ? G.goals.find((g) => g.id === id) : null);
  const mon = (key, o) => new Intl.DateTimeFormat(loc(), o).format(new Date(key + '-01T00:00:00'));
  const ico = (k) => `<span class="g-ico" style="--tint:${TINT[k]};--tint-bg:color-mix(in srgb, ${TINT[k]} 14%, transparent)">${I[k] || I.other}</span>`;
  const errText = (x, left) => ({ too_much: t('gl_am_much', { amount: inr(left || 0) }), bad_input: t('gl_bad'), bad_amount: t('ct_bad_amount'), too_many: t('gl_too_many', { n: G ? G.max : 12 }) }[x.code] || t('inv_err'));

  // ---------- total + monthly bars ----------
  function renderTotal() {
    const peak = Math.max(...G.months.map((m) => m.amount), 0);
    const chg = G.change == null ? '' : `<span class="g-chg ${G.change < 0 ? 'down' : ''}">${G.change < 0 ? '↓' : '↑'} ${t(G.change < 0 ? 'gl_down' : 'gl_up', { n: Math.abs(G.change) })}</span>`;
    const hint = G.goals.length ? t('gl_pct', { pct: G.pct, target: inr(G.target), n: G.goals.length }) : t('gl_no_goal');
    $('#total').innerHTML = `
      <div><div class="lbl">${t('gl_total')}</div><div class="big">${inr(G.total)}</div>${chg}
        <div class="gl-prog" role="progressbar" aria-valuenow="${G.pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${G.pct}%"></i></div><p class="hint">${esc(hint)}</p></div>
      <div class="gl-bars ${peak ? '' : 'is-empty'}" role="img" aria-label="${esc(t('gl_monthly'))}"><span class="ttl">${t('gl_monthly')}</span>
        ${G.months.map((m) => `<div class="gl-bar" title="${esc(inr(m.amount))}"><i style="height:${peak ? Math.max(6, Math.round(m.amount / peak * 100)) : 6}%"></i><span>${esc(mon(m.key, { month: 'short' }))}</span></div>`).join('')}</div>`;
  }

  // ---------- auto-save ----------
  function renderAuto() {
    const r = G.rules, n = ['collect', 'roundup', 'weekly'].filter((k) => r[k].on).length;
    const opts = (list, cur, fmtV) => `<div class="sel sm"><select data-v>${list.map((v) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${fmtV(v)}</option>`).join('')}</select></div>`;
    const row = (k, icon, extra) => `<div class="ctl" data-rule="${k}"><span class="ctl-ico">${icon}</span><div class="ctl-t"><b>${t('au_' + k)}</b><small>${t('au_' + k + '_d')}</small></div>${extra}
      <button class="tgl" role="switch" aria-checked="${r[k].on}" aria-label="${esc(t('au_' + k))}" data-k="${k}"><i></i></button></div>`;
    $('#auto').innerHTML = `<div class="auto-head"><h2>${t('au_title')}</h2>${n ? `<span class="g-chg">${t('au_on', { n })}</span>` : ''}</div>
      <div class="ctl-list">
        ${row('collect', I.check, opts(G.choices.collect, r.collect.pct, (v) => v + '%'))}
        ${row('roundup', I.plus, '')}
        ${row('weekly', I.calendar, opts(G.choices.weekly, r.weekly.amount, (v) => '₹' + new Intl.NumberFormat('en-IN').format(v)))}
      </div><p class="auto-note">${t('au_note')}</p>`;
  }

  async function rule(body) {
    try { G = await api('/api/goals/rule', { method: 'POST', body }); render(); }
    catch { toast(t('inv_err')); load(); }
  }
  $('#auto').addEventListener('click', (e) => {
    const b = e.target.closest('.tgl'); if (!b) return;
    rule({ key: b.dataset.k, on: b.getAttribute('aria-checked') !== 'true' });
  });
  $('#auto').addEventListener('change', (e) => {
    const s = e.target.closest('select[data-v]'); if (!s) return;
    rule({ key: s.closest('[data-rule]').dataset.rule, value: Number(s.value) });
  });

  // ---------- goal cards ----------
  function card(g, i) {
    const date = g.deadline ? mon(g.deadline, { month: 'short', year: 'numeric' }) : '';
    return `<article class="goal enter ${g.done ? 'done' : ''}" style="--i:${Math.min(i, 9)}" data-id="${esc(g.id)}">
      <div class="gh">${ico(g.icon)}${g.done ? `<span class="g-ok">${I.check}${t('gl_reached')}</span>` : date ? `<span class="g-date">${esc(date)}</span>` : '<span></span>'}</div>
      <div class="ring"><svg viewBox="0 0 112 112" aria-hidden="true"><circle class="tr" cx="56" cy="56" r="46"/><circle class="fg" cx="56" cy="56" r="46" stroke-dasharray="${CIRC}" stroke-dashoffset="${CIRC}" data-off="${CIRC * (1 - g.pct / 100)}"/></svg>
        <div class="ringtxt"><b>${g.pct}%</b><small>${t('gl_saved')}</small></div></div>
      <h3 title="${esc(g.name)}">${esc(g.name)}</h3>
      <div class="amt">${esc(t('gl_of', { saved: inr(g.saved), target: inr(g.target) }))}</div>
      <div class="gb"><button class="btn" data-add="${esc(g.id)}" ${g.done ? 'disabled' : ''}>${g.done ? I.check + t('gl_funded') : I.plus + t('gl_add_money')}</button>
        <button class="circ" data-edit="${esc(g.id)}" aria-label="${esc(t('gl_edit'))}" title="${esc(t('gl_edit'))}">${I.edit}</button></div>
    </article>`;
  }

  function renderGoals() {
    const tile = `<button class="goal goal-new enter" id="tileNew"><span class="plus">${I.plus}</span><b>${t('gl_new')}</b><span>${t('gl_new_d')}</span></button>`;
    const ideas = G.goals.length ? '' : `<div class="card" style="grid-column:1/-1;text-align:center"><p class="hint" style="font-size:14px">${t('gl_empty')}</p>
      <div class="starters">${IDEAS.map(([k, v]) => `<button class="btn light" data-idea="${k}" data-t="${v}">${I[k]}${t('ic_' + k)}</button>`).join('')}</div></div>`;
    $('#goals').innerHTML = ideas + G.goals.map(card).join('') + tile;
    requestAnimationFrame(() => requestAnimationFrame(() => document.querySelectorAll('.ring .fg').forEach((c) => { c.style.strokeDashoffset = c.dataset.off; })));   // the ring fills in
  }

  $('#goals').addEventListener('click', (e) => {
    const add = e.target.closest('[data-add]'), ed = e.target.closest('[data-edit]'), idea = e.target.closest('[data-idea]');
    if (add) openMoney(get(add.dataset.add));
    else if (ed) openForm(get(ed.dataset.edit));
    else if (idea) openForm(null, { name: t('ic_' + idea.dataset.idea), target: idea.dataset.t, icon: idea.dataset.idea });
    else if (e.target.closest('#tileNew')) openForm(null);
  });
  $('#newGoal').onclick = () => openForm(null);

  // ---------- dialogs ----------
  function openMoney(g) {
    if (!g) return;
    const m = modal(`<form class="modal-card" novalidate><h3>${esc(t('gl_am_t', { name: g.name }))}</h3><p class="hint">${esc(t('gl_am_left', { amount: inr(g.left) }))}</p>
      <div class="amt-wrap"><span>₹</span><input name="amount" inputmode="decimal" autocomplete="off" maxlength="12" placeholder="0"></div>
      <div class="chips-row">${[500, 1000, 2500].filter((v) => v <= g.left).concat([g.left]).filter((v, i, a) => a.indexOf(v) === i).map((v) => `<button type="button" data-v="${v}">${esc(inr(v))}</button>`).join('')}</div>
      <p class="err" hidden></p><div class="modal-actions"><button class="btn dark" type="submit">${I.plus}${t('gl_add_money')}</button></div></form>`);
    const input = m.el.querySelector('[name=amount]'); input.focus();
    input.oninput = () => { input.value = input.value.replace(/[^\d.,]/g, ''); };
    m.el.querySelector('.chips-row').onclick = (e) => { const b = e.target.closest('[data-v]'); if (b) input.value = b.dataset.v; };
    m.el.querySelector('form').onsubmit = async (e) => {
      e.preventDefault();
      const a = parseFloat(input.value.replace(/,/g, '')), p = m.el.querySelector('.err'), btn = e.target.querySelector('[type=submit]');
      if (!(a > 0)) { p.textContent = t('ct_bad_amount'); p.hidden = false; return; }
      btn.disabled = true;
      try { G = await api('/api/goals/add', { method: 'POST', body: { id: g.id, amount: a } }); m.close(); render(); toast(t('gl_am_done', { amount: inr(a), name: g.name })); }
      catch (x) { p.textContent = errText(x, g.left); p.hidden = false; btn.disabled = false; }
    };
  }

  function openForm(g, preset) {
    const v = g || preset || {};
    let icon = v.icon || 'other';
    const now = new Date(), minMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
    const m = modal(`<form class="modal-card" novalidate><h3>${t(g ? 'gl_edit' : 'gl_new')}</h3>
      <label>${t('gl_f_name')}<input class="inp" name="name" maxlength="40" autocomplete="off" value="${esc(v.name || '')}"></label>
      <div class="row2"><label>${t('gl_f_target')}<input class="inp" name="target" inputmode="decimal" autocomplete="off" maxlength="12" placeholder="₹" value="${esc(v.target || '')}"></label>
      <label>${t('gl_f_date')}<input class="inp" name="deadline" type="month" min="${minMonth}" value="${esc(v.deadline || '')}"></label></div>
      <div><div class="hint" style="margin:0 0 6px;font-weight:500">${t('gl_f_icon')}</div><div class="icon-pick" id="iconPick">${ICONS.map((k) => `<button type="button" data-k="${k}" title="${esc(t('ic_' + k))}" aria-label="${esc(t('ic_' + k))}">${I[k]}</button>`).join('')}</div></div>
      <p class="err" hidden></p>
      <div class="modal-actions">${g ? `<button type="button" class="danger-link" id="gDel">${t('gl_del')}</button>` : ''}<button class="btn dark" type="submit">${t(g ? 'gl_update' : 'gl_create')}</button></div></form>`);
    const paint = () => m.el.querySelectorAll('#iconPick button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.k === icon)));
    paint();
    m.el.querySelector('#iconPick').onclick = (e) => { const b = e.target.closest('[data-k]'); if (b) { icon = b.dataset.k; paint(); } };
    m.el.querySelector('[name=name]').focus();
    m.el.querySelector('form').onsubmit = async (e) => {
      e.preventDefault();
      const f = Object.fromEntries(new FormData(e.target)), p = m.el.querySelector('.err'), btn = e.target.querySelector('[type=submit]');
      const body = { name: f.name, target: String(f.target).replace(/,/g, ''), deadline: f.deadline || null, icon };
      btn.disabled = true;
      try {
        if (g) { G = await api('/api/goals/update', { method: 'POST', body: { ...body, id: g.id } }); toast(t('gl_updated')); }
        else { G = await api('/api/goals', { method: 'POST', body }); toast(t('gl_created', { name: String(f.name).trim() })); }
        m.close(); render();
      } catch (x) { p.textContent = errText(x); p.hidden = false; btn.disabled = false; }
    };
    const del = m.el.querySelector('#gDel');
    if (del) del.onclick = async () => {
      if (!confirm(t('gl_del_ask', { name: g.name }))) return;
      try { G = await api(`/api/goals/${encodeURIComponent(g.id)}`, { method: 'DELETE' }); m.close(); render(); toast(t('gl_deleted')); } catch { toast(t('inv_err')); }
    };
  }

  // ---------- load ----------
  function render() { if (!G) return; renderTotal(); renderAuto(); renderGoals(); }
  onRender(render);
  async function load() { try { G = await api('/api/goals'); render(); } catch { toast(t('err')); } }
  applyStatic(); load();
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !document.querySelector('.modal')) load(); });
})();
