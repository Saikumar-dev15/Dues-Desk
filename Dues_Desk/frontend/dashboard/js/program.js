// Program page: points you earn for what you really do in Dues Desk (add dues, send reminders, collect), tiers and challenges.
// Data: /api/program. Nothing is for sale or redeemable: the points and tiers only unlock more challenge slots and the badge on your Account page.
(() => {
  'use strict';
  const { t, $, esc, api, loc, toast, I, onRender, applyStatic } = Shell;

  const SVG = {
    crown: '<svg viewBox="0 0 24 24"><path d="M4 8l4 4 4-6 4 6 4-4-2 10H6z"/></svg>',
    star: '<svg viewBox="0 0 24 24"><path d="m12 3.5 2.7 5.6 6.1.8-4.5 4.2 1.1 6-5.4-3-5.4 3 1.1-6L3.2 9.9l6.1-.8z"/></svg>',
    check: I.check,
    bell: I.bell,
    plus: '<svg viewBox="0 0 24 24"><rect x="4" y="3.5" width="16" height="17" rx="3"/><path d="M12 8v8M8 12h8"/></svg>',
    cash: '<svg viewBox="0 0 24 24"><rect x="2.5" y="6" width="19" height="12" rx="3"/><circle cx="12" cy="12" r="2.6"/></svg>',
    flag: '<svg viewBox="0 0 24 24"><path d="M5 21V4M5 5h12l-2 4 2 4H5"/></svg>',
    gift: '<svg viewBox="0 0 24 24"><rect x="3.5" y="8" width="17" height="5" rx="1.5"/><path d="M5 13v7h14v-7M12 8v12M12 8S10 3.5 8 5s1 3 4 3zM12 8s2-4.5 4-3-1 3-4 3z"/></svg>',
  };
  const CH = { remind5: SVG.bell, recover: SVG.cash, add3: SVG.plus };
  const EV = { added: SVG.plus, reminder: SVG.bell, ontime: SVG.cash, recovered: SVG.flag, challenge: SVG.gift };

  let P = null, viewTier = null;
  const day = (iso, o = { day: 'numeric', month: 'short' }) => new Intl.DateTimeFormat(loc(), o).format(new Date(iso));
  const num = (n) => new Intl.NumberFormat('en-IN').format(n);

  function renderHero() {
    const cur = P.tiers.find((x) => x.id === P.tier), nx = P.next;
    const pct = nx ? Math.max(0, Math.min(100, Math.round((P.points - cur.at) / (nx.at - cur.at) * 100))) : 100;
    $('#hero').innerHTML = `
      <div class="hero-row"><span class="pg-pill">${SVG.crown}${t('tier_' + P.tier)} ${t('prog_member')}</span><span class="pg-since">${t('prog_since', { date: day(P.since, { day: 'numeric', month: 'short', year: 'numeric' }) })}</span></div>
      <div class="pg-points"><b>${num(P.points)}</b><span>${t('prog_points')}</span></div>
      <div class="pg-bar"><i style="width:${pct}%"></i></div>
      <div class="pg-bar-l"><span>${t('tier_' + P.tier)}</span><span>${nx ? t('prog_left', { n: num(nx.left), tier: t('tier_' + nx.tier) }) : t('prog_top')}</span></div>
      <div class="hero-row bottom"><a class="pg-btn" href="#offers">${SVG.gift}${t('prog_view')}</a><span class="pg-note">${t('prog_slots', { used: P.used, slots: P.slots })}</span></div>`;
  }

  function renderTiers() {
    const id = viewTier || P.tier, info = P.tiers.find((x) => x.id === id);
    const bullets = [t('tier_b_earn'), t('tier_b_slots', { n: info.slots }), id === 'silver' ? t('tier_b_badge_s') : t('tier_b_badge', { tier: t('tier_' + id) })];
    $('#tiers').innerHTML = `
      <div class="card-head"><h2>${t('prog_benefits')}</h2></div>
      <div class="seg2" role="group">${P.tiers.map((x) => `<button data-tier="${x.id}" aria-pressed="${x.id === id}">${t('tier_' + x.id)}</button>`).join('')}</div>
      <ul class="checks">${bullets.map((b) => `<li><span>${SVG.check}</span>${esc(b)}</li>`).join('')}</ul>
      <p class="card-sub">${id === P.tier ? t('prog_current') : P.points >= info.at ? t('prog_reached') : t('prog_unlocks', { n: num(info.at) })}</p>
      <div class="rules">${Object.entries(P.rules).map(([k, v]) => `<span><b>+${v}</b> ${t('rule_' + k)}</span>`).join('')}</div>`;
  }

  function renderOffers() {
    const active = P.challenges.filter((c) => c.state === 'active').length;
    $('#offers').innerHTML = `
      <div class="card-head"><h2>${t('prog_offers')}</h2><span class="chip-o">${t('prog_active', { n: active })}</span></div>
      <p class="card-sub">${t('prog_offers_sub')}</p>
      <div class="offers">${P.challenges.map((c) => {
        const on = c.state === 'active', done = c.state === 'done';
        return `<article class="offer ${on ? 'on' : ''} ${done ? 'done' : ''}">
          <span class="o-ico">${CH[c.id]}</span>
          <h4>${t('ch_' + c.id)}</h4><p>${t('ch_' + c.id + '_d')}</p>
          ${on ? `<div class="o-bar"><i style="width:${c.progress / c.goal * 100}%"></i></div><small class="o-prog">${c.progress} / ${c.goal}</small>` : ''}
          <div class="o-foot"><small>${done ? t('prog_done', { n: c.reward }) : c.state === 'expired' ? t('prog_expired') : c.ends ? t('prog_ends', { date: day(c.ends) }) : c.days ? t('prog_days', { n: c.days }) : t('prog_ongoing')} ${done ? '' : '· +' + c.reward}</small>
            ${done ? `<span class="o-done">${SVG.check}</span>` : `<button class="o-btn ${on ? 'act' : ''}" data-ch="${c.id}" data-on="${on ? 0 : 1}">${on ? SVG.check + t('prog_activated') : t(c.state === 'expired' ? 'prog_again' : 'prog_activate')}</button>`}</div>
        </article>`;
      }).join('')}</div>`;
  }

  function renderHistory() {
    const h = P.history;
    $('#history').innerHTML = `<div class="card-head"><h2>${t('prog_history')}</h2></div>` + (h.length ? `<ul class="hist">${h.map((e) => `
      <li><span class="h-ico">${SVG.star}</span><span class="h-main"><b>${esc(e.kind === 'challenge' ? t('hist_challenge', { title: t('ch_' + e.who) }) : t('hist_' + e.kind, { buyer: e.who }))}</b><small>${esc(day(e.at))}</small></span>
        <span class="h-pts">+${num(e.points)}</span></li>`).join('')}</ul>` : `<p class="empty-note">${t('prog_empty')}</p>`);
  }

  function render() { if (!P) return; renderHero(); renderTiers(); renderOffers(); renderHistory(); }
  onRender(render);

  $('#tiers').addEventListener('click', (e) => { const b = e.target.closest('[data-tier]'); if (b) { viewTier = b.dataset.tier; renderTiers(); } });
  $('#offers').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-ch]'); if (!b) return;
    try { P = await api('/api/program/challenge', { method: 'POST', body: { id: b.dataset.ch, active: b.dataset.on === '1' } }); render(); }
    catch (x) { toast(x.code === 'no_slot' ? t('prog_noslot', { n: P.slots }) : t('inv_err')); }
  });

  async function load() { try { P = await api('/api/program'); render(); } catch { toast(t('err')); } }
  applyStatic(); load();
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
