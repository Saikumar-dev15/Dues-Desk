// Dues Desk voice terminal (frontend/js/app.js). Visual effects live in js/fx/: this file only marks elements (data-reveal, data-genie) and they animate themselves.
// Dues Desk voice terminal. Python (app.py) decides what happens next; the browser only listens, speaks and draws.
// Two voice engines: "sarvam" (Sarvam AI speech-to-text + text-to-speech, via the server) and "browser" (Web Speech API fallback).
'use strict';
const $ = (s) => document.querySelector(s), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const TAG = { hi: 'hi-IN', en: 'en-IN' };
const UI = {
  hi: { idle: 'माइक दबाकर बोलिए', typeonly: 'नीचे टाइप कीजिए या बटन दबाइए', listening: 'सुन रहा हूँ…', thinking: 'समझ रहा हूँ…', speaking: 'बोल रहा हूँ…', stopHint: 'रोकने के लिए दबाइए',
    tagline: 'आवाज़ से बकाया वसूली', hint: 'माइक दबाकर ऐसे बोलिए: “रमेश ट्रेडर्स को 40,000 देना है, कपड़ा, Friday का वादा है।”', placeholder: 'या यहाँ टाइप करें…', send: 'भेजें', buyer: 'नाम', amount: 'रकम', reason: 'सामान', date: 'वादा', entry: 'नई एंट्री', dues: 'बकाया', pending: 'कुल बाकी', count: 'dues', overdue: 'देर से',
    play: 'सुनें', sent: 'भेजा गया', sim: 'Buyer का जवाब सिमुलेट करें', sample: 'नमूना', promised: 'नया वादा मिला', empty: 'अभी कोई dues नहीं हैं।', late: (n) => `${n} दिन देर`,
    sarvam: 'Sarvam आवाज़', browser: 'ब्राउज़र आवाज़', denied: 'माइक की अनुमति दीजिए, फिर दोबारा कोशिश कीजिए।', err: 'माइक काम नहीं कर रहा। नीचे टाइप करके कमांड दीजिए।', nochrome: 'Voice के लिए Chrome में खोलिए। आप नीचे टाइप भी कर सकते हैं।',
    fallback: 'Sarvam से जवाब नहीं मिला, अभी ब्राउज़र की आवाज़ चल रही है।', sttfail: 'आवाज़ समझने में दिक्कत हुई। दोबारा बोलिए या टाइप कीजिए।', badkey: 'Sarvam API key सही नहीं है। .env फ़ाइल में सही key डालिए।',
    novoice: 'इस डिवाइस पर हिंदी आवाज़ नहीं मिली। English चुनिए या Hindi voice install कीजिए।', novoiceEn: 'इस डिवाइस पर English आवाज़ नहीं मिली।' },
  en: { idle: 'Tap the mic and speak', typeonly: 'Type below or tap a button', listening: 'Listening…', thinking: 'Working it out…', speaking: 'Speaking…', stopHint: 'Tap to stop',
    tagline: 'Recover dues by voice', hint: 'Tap the mic and say it like: “Ramesh Traders owes me 40000 for cloth, promised Friday.”', placeholder: 'Or type a command…', send: 'Send', buyer: 'Buyer', amount: 'Amount', reason: 'For', date: 'Promise', entry: 'New entry', dues: 'Dues', pending: 'Total pending', count: 'Dues', overdue: 'Overdue',
    play: 'Play', sent: 'Sent', sim: 'Simulate buyer reply', sample: 'sample', promised: 'New promise received', empty: 'No dues yet.', late: (n) => `${n} day${n === 1 ? '' : 's'} late`,
    sarvam: 'Sarvam voice', browser: 'Browser voice', denied: 'Please allow the microphone, then try again.', err: 'The microphone is not working. Type your command below instead.', nochrome: 'Open in Chrome for voice. You can also type below.',
    fallback: 'Sarvam did not respond, so the browser voice is being used.', sttfail: 'Could not understand the audio. Speak again or type.', badkey: 'The Sarvam API key is not valid. Put the correct key in the .env file.',
    novoice: 'No Hindi voice found on this device. Use English or install a Hindi voice.', novoiceEn: 'No English voice found on this device.' },
};
const FATAL = ['not-allowed', 'service-not-allowed', 'audio-capture', 'network', 'error', 'unsupported'];
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const SILENT_WAV = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YQAAAAA=';
const sid = crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now();
let queued = null, lang = 'hi', engine = 'browser', token = 0, running = false, rec = null, clickResolve = null, last = {}, lastSpoken = '';
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const inr = (n) => '₹' + Number(n || 0).toLocaleString('en-IN');

// ---------- small UI helpers ----------
const orb = $('#mic');
function setStatus(k, text) {
  orb.dataset.state = k;
  $('#status').textContent = text || UI[lang][k] || UI[lang].idle;
  orb.setAttribute('aria-label', running ? UI[lang].stopHint : UI[lang].idle);
}
function setRun(on) { running = on; orb.dataset.run = on ? '1' : '0'; }
function notice(t) { const p = document.createElement('p'); p.className = 'notice'; p.textContent = t; $('#stage').append(p); }
function toast(t) { const d = document.createElement('div'); d.className = 'toast'; d.textContent = t; $('#toasts').append(d); setTimeout(() => d.remove(), 6000); }
function bubble(who, text) {
  const p = document.createElement('p'); p.className = 'bubble ' + who; p.textContent = text;
  const st = $('#stage'); st.append(p); const all = st.querySelectorAll('.bubble:not(.typing)'); if (all.length > 6) all[0].remove();
}
function typing(on) {
  const old = $('#stage .typing'); if (old) old.remove();
  if (on) { const p = document.createElement('p'); p.className = 'bubble typing'; p.innerHTML = '<i></i><i></i><i></i>'; $('#stage').append(p); }
}
function applyLang() {
  const U = UI[lang]; document.documentElement.lang = lang;
  document.querySelectorAll('[data-i18n]').forEach((e) => { e.textContent = U[e.dataset.i18n]; });
  document.querySelectorAll('[data-i18n-ph]').forEach((e) => { e.placeholder = U[e.dataset.i18nPh]; });
  for (const l of ['hi', 'en']) { $('#' + l).className = l === lang ? 'on' : ''; $('#' + l).setAttribute('aria-pressed', l === lang); }
  const st = $('#stage'); if (!st.querySelector('.bubble')) st.innerHTML = `<p class="hint">${esc(U.hint)}</p>`;
  setEngineBadge(); setDiag();
}
function setEngineBadge(ms) {
  const e = $('#engine'); e.hidden = false; e.classList.toggle('on', engine === 'sarvam');
  $('#engineText').textContent = UI[lang][engine];
  e.title = ms ? `${ms} ms` : '';
}

// ---------- server calls ----------
const api = (path, body = {}) => fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sid, lang, ...body }) }).then((r) => r.json());
async function apiVoice(blob) {  // audio -> Sarvam speech-to-text -> conversation engine, all in ONE round trip
  const fd = new FormData(); fd.append('sid', sid); fd.append('lang', lang); fd.append('file', blob, 'speech.wav');
  try {
    const r = await fetch('/api/voice', { method: 'POST', body: fd });
    if (!r.ok) { let j = {}; try { j = await r.json(); } catch {} return { error: j.error || 'http_' + r.status, reason: j.reason }; }
    return await r.json();
  } catch { return { error: 'network' }; }
}

// ---------- speaking: Sarvam audio (with browser voice as the safety net) ----------
const player = new Audio(); player.preload = 'auto';
let audioUnlocked = false, playDone = null;
function unlockAudio() {  // phones only allow sound after a tap, so play a silent clip inside the first tap
  if (audioUnlocked) return; audioUnlocked = true; player.src = SILENT_WAV; player.play().catch(() => {});
}
const audioCache = new Map();  // "lang|text" -> Promise<blob URL | null>
function fetchAudio(text) {
  const k = lang + '|' + text;
  if (audioCache.has(k)) return audioCache.get(k);
  const p = fetch('/api/tts?' + new URLSearchParams({ text, lang })).then((r) => { if (!r.ok) throw new Error(r.status); return r.blob(); })
    .then((b) => URL.createObjectURL(b)).catch(() => { audioCache.delete(k); return null; });
  audioCache.set(k, p);
  if (audioCache.size > 80) { const old = audioCache.keys().next().value; audioCache.get(old).then((u) => u && URL.revokeObjectURL(u)); audioCache.delete(old); }
  return p;
}
function playUrl(url, rate = 1) {
  return new Promise((res) => {
    const done = () => { clearTimeout(t); player.onended = player.onerror = null; playDone = null; res(); };
    const t = setTimeout(done, 25000); playDone = done;
    player.onended = player.onerror = done; player.src = url; player.playbackRate = rate;
    player.play().catch(done);
  });
}
function stopAudio() { player.pause(); if (playDone) playDone(); }

let voices = [];
const voiceFor = () => voices.find((x) => x.lang.replace('_', '-').toLowerCase().startsWith(lang));
function setDiag() {
  const d = $('#diag'), msg = engine === 'browser' && voices.length && !voiceFor() ? (lang === 'hi' ? UI.hi.novoice : UI.en.novoiceEn) : '';
  d.hidden = !msg; d.textContent = msg;
}
const loadVoices = () => { voices = speechSynthesis.getVoices(); setDiag(); };
speechSynthesis.onvoiceschanged = loadVoices; loadVoices();
const words = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
// the browser mic can pick up the app's own voice: ignore transcripts that mostly repeat what the app just said
const isEcho = (t) => { const w = words(t), said = new Set(words(lastSpoken)); return w.length >= 4 && w.filter((x) => said.has(x)).length / w.length >= 0.7; };

function speakBrowser(text, rate = 1) {
  return new Promise((res) => {
    const s = speechSynthesis; s.cancel();
    const u = new SpeechSynthesisUtterance(text); u.lang = TAG[lang]; u.rate = rate;
    const v = voiceFor(); if (v) u.voice = v;
    const t = setTimeout(res, 4000 + text.length * 120);
    u.onend = u.onerror = () => { clearTimeout(t); res(); };
    s.speak(u);
  });
}

// ---------- listening, Sarvam path: record 16 kHz WAV in the browser, stop ~0.7 s after you stop talking ----------
const WORKLET = `class T extends AudioWorkletProcessor{constructor(){super();this.b=new Float32Array(1024);this.n=0}process(i){const c=i[0]&&i[0][0];if(!c)return true;for(let k=0;k<c.length;k++){this.b[this.n++]=c[k];if(this.n===1024){const o=this.b.slice();this.port.postMessage(o,[o.buffer]);this.n=0}}return true}}registerProcessor('pcm-tap',T)`;
const Mic = {
  ctx: null, stream: null, node: null, onChunk: null,
  async open() {  // opened once per session and kept open between turns: no permission or start-up delay on each turn
    if (this.ctx && this.ctx.state !== 'closed') { if (this.ctx.state === 'suspended') await this.ctx.resume(); return; }
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    this.ctx = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
    const src = this.ctx.createMediaStreamSource(this.stream), sink = this.ctx.createGain(); sink.gain.value = 0; sink.connect(this.ctx.destination);
    if (this.ctx.audioWorklet && window.AudioWorkletNode) {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }));
      await this.ctx.audioWorklet.addModule(url); URL.revokeObjectURL(url);
      this.node = new AudioWorkletNode(this.ctx, 'pcm-tap'); this.node.port.onmessage = (e) => this.onChunk && this.onChunk(e.data);
    } else {  // very old browsers
      this.node = this.ctx.createScriptProcessor(1024, 1, 1); this.node.onaudioprocess = (e) => this.onChunk && this.onChunk(new Float32Array(e.inputBuffer.getChannelData(0)));
    }
    src.connect(this.node); this.node.connect(sink);
    if (this.ctx.state === 'suspended') await this.ctx.resume();
  },
  close() {
    this.onChunk = null;
    try { this.stream && this.stream.getTracks().forEach((t) => t.stop()); } catch {}
    try { this.ctx && this.ctx.close(); } catch {}
    this.ctx = this.stream = this.node = null;
  },
};

function beep() {  // short tone: the mic is open, speak now
  try { const c = Mic.ctx, o = c.createOscillator(), g = c.createGain(); o.frequency.value = 880; g.gain.value = 0.05; o.connect(g); g.connect(c.destination); o.start(); o.stop(c.currentTime + 0.09); } catch {}
}

function wav16k(chunks, limit, sr) {  // float chunks at the mic's rate -> 16 kHz mono 16-bit WAV (what Sarvam likes best)
  const n = Math.min(limit, chunks.reduce((a, c) => a + c.length, 0)), all = new Float32Array(n);
  let o = 0; for (const c of chunks) { if (o >= n) break; const part = c.length > n - o ? c.subarray(0, n - o) : c; all.set(part, o); o += part.length; }
  const ratio = sr / 16000, len = Math.floor(n / ratio), buf = new ArrayBuffer(44 + len * 2), dv = new DataView(buf), pcm = new Int16Array(buf, 44, len);
  for (let i = 0; i < len; i++) {
    const a = Math.floor(i * ratio), b = Math.max(a + 1, Math.floor((i + 1) * ratio)); let s = 0;
    for (let j = a; j < b && j < n; j++) s += all[j];
    const v = Math.max(-1, Math.min(1, s / (b - a))); pcm[i] = v < 0 ? v * 32768 : v * 32767;
  }
  const w = (p, t) => { for (let i = 0; i < t.length; i++) dv.setUint8(p + i, t.charCodeAt(i)); };
  w(0, 'RIFF'); dv.setUint32(4, 36 + len * 2, true); w(8, 'WAVEfmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, 16000, true); dv.setUint32(28, 32000, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); w(36, 'data'); dv.setUint32(40, len * 2, true);
  return new Blob([buf], { type: 'audio/wav' });
}

let level = 0, levelRaf = 0;
function levelLoop() { orb.style.setProperty('--lvl', Math.min(1, level * 9).toFixed(2)); levelRaf = orb.dataset.state === 'listening' ? requestAnimationFrame(levelLoop) : 0; if (!levelRaf) orb.style.setProperty('--lvl', 0); }
const startLevel = () => { if (!levelRaf) levelLoop(); };

// Voice activity detection. Listening starts the instant the app stops talking (no pause, no waiting for the beep),
// the room noise is measured continuously, and the last 0.4 s are kept so the first word is never cut off.
function capture(endMs, startMs) {
  return new Promise((resolve) => {
    const sr = Mic.ctx.sampleRate, begin = performance.now();
    let pre = [], preN = 0, chunks = [], n = 0, keep = 0, voiced = 0, started = false, hits = 0, lastVoice = 0, startAt = 0, done = false;
    const recent = [];  // recent loudness values; the quiet quarter of them is the room noise
    const noise = () => { if (!recent.length) return 0.006; const a = recent.slice().sort((x, y) => x - y); return a[Math.floor(a.length * 0.25)]; };
    const fin = (r) => { if (done) return; done = true; Mic.onChunk = null; capture.cancel = null; level = 0; resolve(r); };
    capture.cancel = () => fin({ event: 'aborted' });
    Mic.onChunk = (f) => {
      if (done) return;
      const now = performance.now(); let sum = 0; for (let i = 0; i < f.length; i++) sum += f[i] * f[i];
      const rms = Math.sqrt(sum / f.length);
      const thr = Math.max(0.01, Math.min(0.04, noise() * 2.2 + 0.004)), loud = rms > thr, still = rms > thr * 0.7;  // "still" keeps soft word endings
      level = rms;
      if (!started) {
        recent.push(rms); if (recent.length > 40) recent.shift();
        pre.push(f); preN += f.length; while (preN - pre[0].length > sr * 0.4) preN -= pre.shift().length;
        hits = loud && now - begin > 170 ? hits + 1 : 0;  // ignore our own beep for the first 170 ms
        if (hits >= 3) { started = true; startAt = lastVoice = now; chunks = pre; pre = []; n = preN; keep = n; voiced = 0; }
        else if (now - begin > startMs) fin({ event: 'silence' });
        return;
      }
      chunks.push(f); n += f.length;
      if (still) { lastVoice = now; keep = n; }
      if (loud) voiced += f.length;
      if (now - lastVoice > endMs) {
        if (voiced < sr * 0.2) { started = false; hits = 0; chunks = []; pre = []; preN = n = voiced = 0; return; }  // a click or cough, not speech
        fin({ audio: wav16k(chunks, keep + sr * 0.25, sr), ms: Math.round(now - startAt) });
      } else if (now - startAt > 14000) fin({ audio: wav16k(chunks, n, sr), ms: 14000 });  // Sarvam accepts up to 30 s; 14 s is plenty for one due
    };
  });
}
// How long to wait after you stop talking: short for yes/no, longer for a whole sentence with natural pauses.
const endFor = (step) => (['confirm', 'ask_rem', 'ask_send', 'ask_tone'].includes(step) ? 600 : step === 'greet' ? 1200 : 950);

async function hearSarvam(res) {
  setStatus('listening'); startLevel();
  const stopper = new Promise((r) => { clickResolve = r; });
  const cap = capture(endFor(res.step), res.step === 'greet' ? 10000 : 8000);  // already recording while the beep plays
  setTimeout(beep, 20);
  const r = await Promise.race([cap, stopper]);
  if (capture.cancel) capture.cancel();
  return r;
}

// ---------- listening, browser fallback (Chrome Web Speech) ----------
function listen(minWords, onStart) {
  return new Promise((res) => {
    if (!SR) return res({ event: 'unsupported' });
    rec = new SR(); rec.lang = TAG[lang]; rec.interimResults = true; rec.continuous = true;
    let done = false, text = '', conf = 0, timer, endTimer;
    const fin = (r) => { if (done) return; done = true; clearTimeout(timer); clearTimeout(endTimer); try { rec.stop(); } catch {} res(r); };
    const wrap = () => { const t = text.trim(); fin(!t ? { event: 'silence' } : (conf > 0 && conf < 0.25) || t.split(/\s+/).length < minWords ? { event: 'unclear' } : { text: t }); };
    rec.onaudiostart = () => { if (onStart) onStart(); timer = setTimeout(() => fin({ event: 'silence' }), 8000); };
    rec.onresult = (e) => {
      text = ''; let n = 0, c = 0;
      for (const r of e.results) { text += r[0].transcript + ' '; if (r.isFinal) { c += r[0].confidence; n++; } }
      conf = n ? c / n : 0;
      clearTimeout(timer); clearTimeout(endTimer); endTimer = setTimeout(wrap, text.trim().split(/\s+/).length <= 3 ? 600 : 1100);
    };
    rec.onerror = (e) => fin({ event: e.error === 'no-speech' ? 'silence' : e.error });
    rec.onend = wrap;
    try { rec.start(); } catch { fin({ event: 'error' }); }
  });
}
async function hearBrowser(minWords) {
  await sleep(150);
  for (let k = 0; k < 3; k++) {
    const r = await Promise.race([listen(minWords, () => setStatus('listening')), new Promise((x) => { clickResolve = x; })]);
    try { rec && rec.abort(); } catch {}  // a tapped button must not leave the mic running
    if (!(r.text && isEcho(r.text))) return r;
  }
  return { event: 'silence' };
}

// ---------- drawing ----------
const CHECK = '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
const SPEAKER = '<svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/></svg>';
// Marks an element for Clip Path Reveal (js/fx/clip-reveal.js plays it as soon as it is inserted). `quiet` mutes it during the language switch.
let quiet = false;
const rv = (kind, delay = 0, from = '') => (quiet ? '' : ` data-reveal="${kind}"${delay ? ` data-reveal-delay="${delay}"` : ''}${from ? ` data-reveal-from="${from}"` : ''}`);
// draw() rebuilds the whole panel on every turn, so we remember what was already on screen: only NEW things get revealed.
const seen = new Set();
let prevDraft = {}, prevStats = null;
function draw(res) {
  const U = UI[lang]; last = res;
  if (res.stats) {
    const s = res.stats, p = prevStats, first = !p;
    // first load: the three totals rise one after another. later: only a number that changed wipes in.
    const dd = (k, cls, v, i) => `<dd class="${cls}"${first ? rv('rise', 120 + i * 90) : p[k] !== s[k] ? rv('wipe') : ''}>${v}</dd>`;
    $('#stats').innerHTML = `<div><dt>${U.pending}</dt>${dd('total', 'money', inr(s.total), 0)}</div><div><dt>${U.count}</dt>${dd('count', '', s.count, 1)}</div><div><dt>${U.overdue}</dt>${dd('overdue', s.overdue ? 'bad' : '', s.overdue, 2)}</div>`;
    prevStats = { ...s };
  }
  const tip = $('#tip'); tip.textContent = res.hint || ''; tip.hidden = !res.hint;
  $('#opts').innerHTML = (res.opts || []).map((o) => `<button data-v="${esc(o.label)}">${esc(o.label)}</button>`).join('');
  $('#chips').innerHTML = (res.chips || []).map((c) => `<button data-v="${esc(c)}">${esc(c)}</button>`).join('');
  const d = res.draft, r = res.reminder; let h = '';
  if (d) {
    const rows = [['buyer', d.buyer], ['amount', d.amount ? inr(d.amount) : ''], ['reason', d.reason], ['date', d.date]], got = rows.filter((x) => x[1]).length;
    // a field that has just been filled: its tick opens as a circle and its value wipes in, like writing it into the khata
    h += `<section class="entry"><h3>${U.entry}<small>${got}/4</small></h3><ul>${rows.map(([k, v]) => { const fresh = v && prevDraft[k] !== v; return `<li class="${v ? 'ok' : ''}"><span class="tick"${fresh ? rv('circle') : ''}>${CHECK}</span><span class="k">${U[k]}</span><span class="v ${k === 'amount' && v ? 'money' : ''}"${fresh ? rv('wipe', 90) : ''}>${esc(v) || '—'}</span></li>`; }).join('')}</ul></section>`;
    prevDraft = Object.fromEntries(rows);
  } else prevDraft = {};
  if (r) {
    const rk = r.tone + '|' + r.text, sk = rk + '|sent|' + r.sentAt, freshMsg = !seen.has(rk), freshSent = r.sentAt && !seen.has(sk);
    seen.add(rk); if (r.sentAt) seen.add(sk);
    // the reminder opens as a circle from its bottom-right corner, where a chat bubble's tail is
    h += `<section class="rem"><div class="msg"${freshMsg ? rv('circle', 0, '100% 100%') : ''}><span class="tone">${esc(r.tone)}</span><p>${esc(r.text)}</p><code>upi://pay?pa=demo@upi&amp;am=${r.amount}&amp;cu=INR</code></div><div class="row"><button class="btn" data-act="play">${SPEAKER}${U.play}</button>${r.sentAt ? `<span class="sent"${freshSent ? rv('wipe') : ''}>✓ ${U.sent} ${r.sentAt}</span>` : ''}${r.sentAt && !running ? `<button class="btn ghost" data-act="reply">${U.sim}</button>` : ''}</div></section>`;
  }
  const dues = res.dues || []; let fresh = 0;
  // every ledger row is a 3D slip. data-genie + the .g wrapper let Genie Scroll squeeze it into the orb (js/fx/genie-scroll.js).
  const row = (x) => {
    const key = [x.buyer, x.amount, x.reason, x.date].join('|'), isNew = !seen.has(key); seen.add(key);
    return `<li data-genie class="${x.overdue ? 'late' : ''}"><div class="g"><div class="slip"${isNew ? rv('wipe', 120 + 70 * fresh++) : ''}><b>${esc(x.buyer)}</b><span class="amt money">${inr(x.amount)}</span><small><span>${esc(x.reason || '')}</span><span>${esc(x.date)}</span>${x.overdue ? `<span class="flag">${U.late(x.late || 1)}</span>` : ''}${x.replied && x.newPromise ? `<span class="ok">✓ ${U.promised}: ${esc(x.newPromise)}</span>` : ''}${x.sample ? `<span>${U.sample}</span>` : ''}</small></div></div></li>`;
  };
  h += `<section class="ledger"><h3>${U.dues}<small>${dues.length}</small></h3>` + (dues.length ? '<ol>' + dues.map(row).join('') + '</ol>' : `<p class="empty">${U.empty}</p>`) + '</section>';
  $('#cards').innerHTML = h;
}

async function show(res, my) {
  draw(res);
  const lines = res.say || []; lastSpoken = lines.join(' ');
  const jobs = engine === 'sarvam' ? lines.map(fetchAudio) : [];  // every sentence is fetched in parallel; the first one plays the moment it is ready
  for (const [i, line] of lines.entries()) {
    if (my !== token || queued) return;
    bubble((res.who && res.who[i]) || 'app', line); setStatus('speaking');
    if (engine === 'sarvam') {
      const url = await jobs[i]; if (my !== token || queued) return;
      if (url) await playUrl(url, res.slow ? 0.85 : 1); else await speakBrowser(line, res.slow ? 0.7 : 1);
    } else await speakBrowser(line, res.slow ? 0.7 : 1);
  }
}

// ---------- the conversation loop ----------
function stop() {
  token++; setRun(false); stopAudio(); speechSynthesis.cancel(); typing(false);
  try { rec && rec.abort(); } catch {}
  if (capture.cancel) capture.cancel();
  if (clickResolve) clickResolve({ event: 'aborted' });
  Mic.close(); queued = null; setStatus('idle');
}

async function run(first) {
  stop(); const my = token; setRun(true);
  $('#stage').innerHTML = ''; unlockAudio();
  let pending = first, micOK = false;
  const micReady = engine === 'sarvam'
    ? Mic.open().then(() => true).catch((e) => { notice(e && e.name === 'NotAllowedError' ? UI[lang].denied : UI[lang].err); return false; })  // opens while the greeting loads
    : Promise.resolve(!!SR);
  let res = await api('/api/start'); micOK = await micReady;
  if (pending) res.say = [];  // a tapped or typed command skips the greeting
  for (;;) {
    await show(res, my); if (my !== token) return;
    if (res.done || res.end) break;
    let inp;
    if (queued) { pending = queued; queued = null; }
    if (pending) { inp = { text: pending }; pending = null; }
    else if (micOK) inp = engine === 'sarvam' ? await hearSarvam(res) : await hearBrowser(res.minWords);
    else { setStatus('idle', UI[lang].typeonly); inp = await new Promise((r) => { clickResolve = r; }); }
    clickResolve = null; if (my !== token) return;
    if (FATAL.includes(inp.event)) {  // the browser mic failed: continue with typing only
      micOK = false; notice(inp.event === 'not-allowed' ? UI[lang].denied : UI[lang].err); setStatus('idle', UI[lang].typeonly);
      inp = await new Promise((r) => { clickResolve = r; }); clickResolve = null; if (my !== token) return;
    }
    if (inp.event === 'aborted') return;
    if (inp.audio) {
      setStatus('thinking'); typing(true);
      const t0 = performance.now(); res = await apiVoice(inp.audio); typing(false); if (my !== token) return;
      if (res.error) {  // Sarvam is unreachable or disabled: carry on with the browser voice
        engine = 'browser'; setEngineBadge(); setDiag(); toast(res.reason === 'invalid_key' ? UI[lang].badkey : UI[lang].fallback);
        micOK = !!SR; if (!micOK) notice(UI[lang].nochrome);
        res = await api('/api/turn', { event: 'unclear' });
      } else {
        if (res.heard) bubble('owner', res.heard);
        if (res.warn) { toast(res.warn === 'invalid_key' ? UI[lang].badkey : UI[lang].sttfail); if (res.warn === 'invalid_key') { engine = 'browser'; setEngineBadge(); } }
        setEngineBadge(Math.round(performance.now() - t0)); console.info(`[dues-desk] speech ${inp.ms} ms, round trip ${Math.round(performance.now() - t0)} ms (server speech-to-text ${res.ms} ms)`);
      }
    } else {
      if (inp.text) bubble('owner', inp.text);
      typing(true); res = await api('/api/turn', inp); typing(false); if (my !== token) return;
    }
    if (res.opts && res.opts.length === 0 && !(res.say || []).length && !res.done) break;
  }
  if (my === token) { setRun(false); Mic.close(); setStatus('idle'); draw(last); }
}

async function replyAsBuyer() {
  const my = token, res = await api('/api/reply'); if (!res.say || !res.say.length) return;
  unlockAudio(); await show(res, my); setStatus('idle');
}

// ---------- wiring ----------
orb.onclick = () => (running ? stop() : run());
const choose = (v) => {
  if (!running) return run(v);
  if (clickResolve) return clickResolve({ text: v });
  queued = v; stopAudio(); speechSynthesis.cancel();  // tapped while the app is still talking: stop talking and move on at once
};
$('#typed').onsubmit = (e) => { e.preventDefault(); const v = $('#typedText').value.trim(); if (!v) return; $('#typedText').value = ''; choose(v); };
$('#chips').onclick = (e) => { const v = e.target.dataset.v; if (v) choose(v); };
$('#opts').onclick = (e) => { const v = e.target.dataset.v; if (v) choose(v); };
$('#cards').onclick = async (e) => {
  const b = e.target.closest('[data-act]'); if (!b) return;
  if (b.dataset.act === 'play' && last.reminder) {
    unlockAudio(); stopAudio(); speechSynthesis.cancel();
    const url = engine === 'sarvam' ? await fetchAudio(last.reminder.text) : null;
    if (url) playUrl(url); else speakBrowser(last.reminder.text);
  }
  if (b.dataset.act === 'reply') { stop(); await replyAsBuyer(); draw(last); }
};
for (const l of ['hi', 'en']) $('#' + l).onclick = (e) => {
  if (l === lang) return; if (running) stop();
  // the new language opens as a circle growing out of the button (Clip Path Reveal via the View Transitions API). Per-item reveals are muted meanwhile.
  const update = async () => { quiet = true; lang = l; applyLang(); setStatus('idle'); try { await refresh(); } finally { quiet = false; } };
  if (window.ClipReveal) ClipReveal.circleTransition(e.currentTarget, update); else update();
};
const refresh = () => api('/api/start').then(draw);

(async function boot() {
  try { const c = await (await fetch('/api/config')).json(); engine = c.sarvam ? 'sarvam' : 'browser'; } catch { engine = 'browser'; }
  applyLang(); setStatus('idle');
  if (engine === 'browser' && !SR) notice(UI.hi.nochrome);
  refresh();
})();
