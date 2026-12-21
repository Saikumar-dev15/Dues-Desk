// Microphone and speech for Sage. Uses I18N.lang, so voice always matches the dashboard language.
window.SageVoice = (() => {
'use strict';
const TAG = { hi: 'hi-IN', en: 'en-IN', te: 'te-IN', ta: 'ta-IN', kn: 'kn-IN' }, SR = window.SpeechRecognition || window.webkitSpeechRecognition, synth = window.speechSynthesis;
const SILENT_WAV = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YQAAAAA=';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let lang = 'en', clickResolve = null, rec = null, lastSpoken = '', orbEl = null, onState = () => {};
const orb = () => orbEl, setStatus = (s) => onState(s);
// ---------- speaking: Sarvam audio (with browser voice as the safety net) ----------
const player = new Audio(); player.preload = 'auto';
let audioUnlocked = false, playDone = null;
function unlockAudio() {  // phones only allow sound after a tap, so play a silent clip inside the first tap
  if (audioUnlocked) return; audioUnlocked = true; player.src = SILENT_WAV; player.play().catch(() => {});
}
const audioCache = new Map();  // "lang|text" -> Promise<blob URL | null>
let lastError = null;         // why the last Sarvam voice request failed ({status, error, message}), so the page can say so instead of staying silent
function fetchAudio(text) {
  const k = lang + '|' + text;
  if (audioCache.has(k)) return audioCache.get(k);
  const signal = window.AbortSignal && AbortSignal.timeout ? AbortSignal.timeout(10000) : undefined;   // a voice that takes >10 s is not worth waiting for: the browser voice takes over
  const p = fetch('/api/tts?' + new URLSearchParams({ text, lang }), { signal })
    .then(async (r) => {
      if (!r.ok) { let j = {}; try { j = await r.json(); } catch { /* not JSON */ } lastError = { status: j.status || r.status, error: j.error || '', message: j.message || '' }; throw new Error(r.status); }
      lastError = null; return r.blob();
    })
    .then((b) => URL.createObjectURL(b)).catch((e) => { if (!lastError) lastError = { status: e && e.name === 'TimeoutError' ? 'timeout' : 'network', error: '', message: '' }; audioCache.delete(k); return null; });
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
function setDiag() {}
const loadVoices = () => { voices = synth ? synth.getVoices() : []; };
if (synth) synth.onvoiceschanged = loadVoices; loadVoices();
const words = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
// the browser mic can pick up the app's own voice: ignore transcripts that mostly repeat what the app just said
const isEcho = (t) => { const w = words(t), said = new Set(words(lastSpoken)); return w.length >= 4 && w.filter((x) => said.has(x)).length / w.length >= 0.7; };

function speakBrowser(text, rate = 1) {
  return new Promise((res) => {
    const s = synth; if (!s) return res(); s.cancel();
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
function levelLoop() { orb().style.setProperty('--lvl', Math.min(1, level * 9).toFixed(2)); levelRaf = orb().dataset.state === 'listening' ? requestAnimationFrame(levelLoop) : 0; if (!levelRaf) orb().style.setProperty('--lvl', 0); }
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
const endFor = (step) => (['confirm', 'ask_rem', 'ask_send', 'ask_tone'].includes(step) ? 450 : step === 'greet' ? 900 : 700);   // ms of quiet = you are done; was 600 / 1200 / 950, so every turn answers ~0.3 s sooner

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


return {
  Mic, hasSR: !!SR, unlockAudio, fetchAudio, get lastError() { return lastError; }, playUrl, speakBrowser, hearSarvam, hearBrowser,
  setup(el, fn) { orbEl = el; onState = fn; },
  sync(l, said) { lang = l; if (said !== undefined) lastSpoken = said; },
  stop() { stopAudio(); if (synth) synth.cancel(); try { rec && rec.abort(); } catch {} if (capture.cancel) capture.cancel(); if (clickResolve) clickResolve({ event: 'aborted' }); clickResolve = null; },
};
})();
