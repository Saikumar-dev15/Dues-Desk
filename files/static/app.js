// Thin voice terminal: the browser listens/speaks, Python (app.py) decides what happens next.
const $ = (s) => document.querySelector(s), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const TAG = { hi: 'hi-IN', en: 'en-IN' };
const UI = {
  hi: { idle: 'माइक दबाकर बोलिए', listening: 'सुन रहा हूँ…', speaking: 'बोल रहा हूँ…', buyer: 'नाम', amount: 'रकम', reason: 'सामान', date: 'वादा', play: '▶ सुनें', sent: '✓ भेजा गया', sim: 'Buyer का जवाब सिमुलेट करें', denied: 'माइक की अनुमति दीजिए, फिर दोबारा कोशिश कीजिए।', err: 'माइक काम नहीं कर रहा। नीचे टाइप करके कमांड दीजिए।', nochrome: 'Voice के लिए Chrome में खोलिए। आप नीचे टाइप भी कर सकते हैं।' },
  en: { idle: 'Tap the mic and speak', listening: 'Listening…', speaking: 'Speaking…', buyer: 'Buyer', amount: 'Amount', reason: 'For', date: 'Promise', play: '▶ Play', sent: '✓ Sent', sim: 'Simulate buyer reply', denied: 'Please allow the microphone, then try again.', err: 'The microphone is not working. Type your command below instead.', nochrome: 'Open in Chrome for voice. You can also type below.' },
};
const FATAL = ['not-allowed', 'service-not-allowed', 'audio-capture', 'network', 'error', 'unsupported'];
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let lang = 'hi', sid = (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now()), token = 0, running = false, rec = null, clickResolve = null, last = {};
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

const setStatus = (k) => { $('#status').textContent = UI[lang][k] || UI[lang].idle; $('#mic').className = 'mic ' + k; };
const notice = (t) => { const p = document.createElement('p'); p.className = 'notice'; p.textContent = t; $('#stage').append(p); };
function bubble(who, text) {
  const p = document.createElement('p'); p.className = 'bubble ' + who; p.textContent = text;
  const st = $('#stage'); st.append(p); while (st.children.length > 5) st.firstChild.remove();
}
const api = (path, body = {}) => fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sid, lang, ...body }) }).then((r) => r.json());

let voices = [], lastSpoken = '';
const voiceFor = () => voices.find((x) => x.lang.replace('_', '-').toLowerCase().startsWith(lang));
function setDiag() {
  $('#diag').textContent = voices.length === 0 || voiceFor() ? '' : lang === 'hi'
    ? 'No Hindi voice found on this device, so the app cannot speak Hindi. Use English, or install a Hindi voice (Windows: Settings > Time & language > Speech).'
    : 'No English voice found on this device.';
}
const loadVoices = () => { voices = speechSynthesis.getVoices(); setDiag(); };
speechSynthesis.onvoiceschanged = loadVoices; loadVoices();
const words = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
// The mic can pick up the app's own voice. Ignore transcripts that mostly repeat what the app just said.
const isEcho = (t) => { const w = words(t), said = new Set(words(lastSpoken)); return w.length >= 4 && w.filter((x) => said.has(x)).length / w.length >= 0.7; };

function speak(text, rate = 1) {
  return new Promise((res) => {
    const s = speechSynthesis; s.cancel();
    const u = new SpeechSynthesisUtterance(text); u.lang = TAG[lang]; u.rate = rate;
    const v = voiceFor(); if (v) u.voice = v;
    const t = setTimeout(res, 4000 + text.length * 120);
    u.onend = u.onerror = () => { clearTimeout(t); res(); };
    s.speak(u);
  });
}

function beep() { // short tone: the mic is open, speak now
  try { const c = new (window.AudioContext || window.webkitAudioContext)(), o = c.createOscillator(), g = c.createGain(); o.frequency.value = 880; g.gain.value = 0.08; o.connect(g); g.connect(c.destination); o.start(); o.stop(c.currentTime + 0.12); setTimeout(() => c.close(), 400); } catch {}
}

function listen(minWords, onStart) {
  return new Promise((res) => {
    if (!SR) return res({ event: 'unsupported' });
    rec = new SR(); rec.lang = TAG[lang]; rec.interimResults = true; rec.continuous = true;
    let done = false, text = '', conf = 0, timer, endTimer;
    const fin = (r) => { if (done) return; done = true; clearTimeout(timer); clearTimeout(endTimer); try { rec.stop(); } catch {} res(r); };
    const wrap = () => { const t = text.trim(); fin(!t ? { event: 'silence' } : (conf > 0 && conf < 0.25) || t.split(/\s+/).length < minWords ? { event: 'unclear' } : { text: t }); };
    rec.onaudiostart = () => { if (onStart) onStart(); timer = setTimeout(() => fin({ event: 'silence' }), 9000); };
    rec.onresult = (e) => {
      text = ''; let n = 0, c = 0;
      for (const r of e.results) { text += r[0].transcript + ' '; if (r.isFinal) { c += r[0].confidence; n++; } }
      conf = n ? c / n : 0;
      clearTimeout(timer); clearTimeout(endTimer); endTimer = setTimeout(wrap, text.trim().split(/\s+/).length <= 3 ? 800 : 1600); // finish after 1.6s of quiet, so pauses mid-sentence are kept
    };
    rec.onerror = (e) => fin({ event: e.error === 'no-speech' ? 'silence' : e.error });
    rec.onend = wrap;
    try { rec.start(); } catch { fin({ event: 'error' }); }
  });
}

function draw(res) {
  const U = UI[lang]; last = res;
  $('#opts').innerHTML = (res.opts || []).map((o) => `<button data-v="${esc(o.label)}">${esc(o.label)}</button>`).join('');
  $('#chips').innerHTML = (res.chips || []).map((c) => `<button data-v="${esc(c)}">${esc(c)}</button>`).join('');
  const d = res.draft, r = res.reminder;
  let h = '';
  if (d) h += `<section class="ledger"><div><span>${U.buyer}</span><b>${esc(d.buyer) || '—'}</b></div><div><span>${U.amount}</span><b class="money">${d.amount ? '₹' + d.amount.toLocaleString('en-IN') : '—'}</b></div><div><span>${U.reason}</span><b>${esc(d.reason) || '—'}</b></div><div><span>${U.date}</span><b>${esc(d.date) || '—'}</b></div></section>`;
  if (r) h += `<section class="reminder"><p>${esc(r.text)}</p><code>upi://pay?pa=demo@upi&amp;am=${r.amount}&amp;cu=INR</code><div class="row"><button data-act="play">${U.play}</button>${r.sentAt ? `<span class="sent">${U.sent} ${r.sentAt}</span>` : ''}</div>${r.sentAt && !running ? `<button class="ghost" data-act="reply">${U.sim}</button>` : ''}</section>`;
  if (res.dues && res.dues.length) h += '<section class="dues">' + res.dues.map((x) => `<p><b>${esc(x.buyer)}</b><span class="money">₹${x.amount.toLocaleString('en-IN')}</span><em>${x.overdue ? '⚠ ' : ''}${esc(x.date)}${x.replied ? ' ✓' : ''}${x.sample ? ' (sample)' : ''}</em></p>`).join('') + '</section>';
  $('#cards').innerHTML = h;
}

async function show(res, my) {
  draw(res);
  lastSpoken = (res.say || []).join(' ');
  for (const [i, line] of (res.say || []).entries()) {
    if (my !== token) return;
    bubble((res.who && res.who[i]) || 'app', line); setStatus('speaking');
    await speak(line, res.slow ? 0.7 : 1);
  }
}

function stop() {
  token++; running = false; speechSynthesis.cancel();
  try { rec && rec.abort(); } catch {}
  if (clickResolve) clickResolve({ event: 'aborted' });
  setStatus('idle');
}

async function run(first) {
  stop(); const my = token; running = true;
  $('#stage').innerHTML = ''; $('#mic').textContent = '■';
  let pending = first; // a tapped suggestion or typed command is used as the first command
  let micOK = !!SR;
  let res = await api('/api/start');
  for (;;) {
    await show(res, my); if (my !== token) return;
    if (res.done || res.end) break;
    let inp; if (pending) { inp = { text: pending }; pending = null; } else if (micOK) inp = await hearReal(res.minWords); else inp = await new Promise((r) => { clickResolve = r; });
    clickResolve = null; if (my !== token) return;
    if (FATAL.includes(inp.event)) { micOK = false; notice(inp.event === 'not-allowed' ? UI[lang].denied : UI[lang].err); setStatus('idle'); inp = await new Promise((r) => { clickResolve = r; }); clickResolve = null; if (my !== token) return; }
    if (inp.event === 'aborted') return;
    if (inp.text) bubble('owner', inp.text);
    res = await api('/api/turn', inp);
    if (res.opts && res.opts.length === 0 && !res.say.length && !res.done) break;
  }
  if (my === token) { running = false; $('#mic').textContent = '🎤'; setStatus('idle'); draw(last); }
}

async function hearReal(minWords) {
  await sleep(250); // let the speaker finish so the mic does not hear the app itself
  for (let k = 0; k < 3; k++) {
    const r = await Promise.race([listen(minWords, () => { setStatus('listening'); beep(); }), new Promise((x) => { clickResolve = x; })]);
    try { rec && rec.abort(); } catch {} // a tapped button must not leave the mic running
    if (!(r.text && isEcho(r.text))) return r;
  }
  return { event: 'silence' };
}

async function reply() {
  const my = token, res = await api('/api/reply'); if (!res.say || !res.say.length) return;
  await show(res, my);
}

$('#mic').onclick = () => (running ? (stop(), $('#mic').textContent = '🎤') : run());
$('#typed').onsubmit = (e) => { e.preventDefault(); const v = $('#typedText').value.trim(); if (!v) return; $('#typedText').value = ''; if (running && clickResolve) clickResolve({ text: v }); else run(v); };
$('#chips').onclick = (e) => { const v = e.target.dataset.v; if (!v) return; if (running && clickResolve) clickResolve({ text: v }); else run(v); };
$('#opts').onclick = (e) => { const v = e.target.dataset.v; if (v && clickResolve) clickResolve({ text: v }); };
$('#cards').onclick = async (e) => {
  const a = e.target.dataset.act;
  if (a === 'play' && last.reminder) { speechSynthesis.cancel(); speak(last.reminder.text); }
  if (a === 'reply') { stop(); await reply(); draw(last); }
};
for (const l of ['hi', 'en']) $('#' + l).onclick = () => { if (running) return; lang = l; document.documentElement.lang = l; $('#hi').className = l === 'hi' ? 'on' : ''; $('#en').className = l === 'en' ? 'on' : ''; setStatus('idle'); setDiag(); refresh(); };
const refresh = () => api('/api/start').then(draw);
setStatus('idle'); if (!SR) notice(UI.hi.nochrome); refresh();
