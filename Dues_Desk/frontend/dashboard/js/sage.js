// Sage: the voice + chat assistant on the dashboard. app.py decides what to say; this draws it, listens and speaks.
(() => {
'use strict';
const NAME = 'Sage';   // rename the assistant here
const V = SageVoice, { $, esc, inr, sid, store, I } = Shell;
const TXT = {
  en: { hi: `Hi, I’m ${NAME}`, intro: 'Speak or type. I can add a due and tell you whom to remind.', ph: 'Type here…', idle: 'Ready', listening: 'Listening… tap the mic to stop', thinking: 'Working it out…', speaking: 'Speaking…',
    add: 'Add a new due', remind: 'Who should I remind first?', all: 'Show all dues', show: 'Show {b}', open: `Open ${NAME}`, close: 'Close', fresh: 'New chat', sound: 'Voice replies', mic: 'Speak', send: 'Send', play: 'Play', sim: 'Simulate buyer reply', sent: 'Sent', demo: 'Demo: nothing reaches the buyer’s phone yet.', entry: 'New entry',
    f: ['Buyer', 'Amount', 'For', 'Promise'], denied: 'Allow the microphone, then tap it again. You can also type.', nomic: 'Voice does not work in this browser here. Please type.', fail: 'Could not reach the server. Try again.', stt: 'I could not use Sarvam voice just now. Tap the mic again or type.', sarvam: 'Sarvam voice', browser: 'Browser voice', sentWa: 'Reminder sent on WhatsApp.', sentDemo: 'Demo: the reminder is saved in the chat. Nothing reached the buyer’s phone.', sentChat: 'Reminder saved in the buyer’s chat.', noPhone: 'No phone number for this buyer, so the reminder is saved in the chat only.', sendFail: 'Could not send the reminder. Please try again.', typeNumber: 'Please type or enter the phone number here.' },
  hi: { hi: `नमस्ते, मैं ${NAME} हूँ`, intro: 'बोलिए या लिखिए। मैं due जोड़ सकता हूँ और बता सकता हूँ कि किसे याद दिलाना है।', ph: 'यहाँ लिखें…', idle: 'तैयार', listening: 'सुन रहा हूँ… रोकने के लिए माइक दबाएँ', thinking: 'समझ रहा हूँ…', speaking: 'बोल रहा हूँ…',
    add: 'नया due जोड़ो', remind: 'पहले किसे reminder भेजूँ?', all: 'मेरे सारे dues दिखाओ', show: '{b} दिखाओ', open: `${NAME} खोलें`, close: 'बंद करें', fresh: 'नई चैट', sound: 'आवाज़ में जवाब', mic: 'बोलें', send: 'भेजें', play: 'सुनें', sim: 'Buyer का जवाब सिमुलेट करें', sent: 'भेजा गया', demo: 'डेमो: अभी ग्राहक के फ़ोन पर कुछ नहीं जाता।', entry: 'नई एंट्री',
    f: ['नाम', 'रकम', 'सामान', 'वादा'], denied: 'माइक की अनुमति दें, फिर दोबारा दबाएँ। आप लिख भी सकते हैं।', nomic: 'इस ब्राउज़र में आवाज़ नहीं चलती। लिखकर बताइए।', fail: 'सर्वर से जवाब नहीं मिला। दोबारा कोशिश करें।', stt: 'अभी Sarvam आवाज़ नहीं चली। माइक फिर दबाएँ या लिखें।', sarvam: 'Sarvam आवाज़', browser: 'ब्राउज़र आवाज़', sentWa: 'Reminder WhatsApp पर भेजा गया।', sentDemo: 'डेमो: reminder chat में सेव हुआ। अभी ग्राहक के फ़ोन पर कुछ नहीं गया।', sentChat: 'Reminder ग्राहक की chat में सेव हुआ।', noPhone: 'इस ग्राहक का फ़ोन नंबर नहीं है, इसलिए reminder सिर्फ़ chat में सेव हुआ।', sendFail: 'Reminder नहीं भेजा जा सका। फिर से कोशिश करें।', typeNumber: 'फ़ोन नंबर यहीं टाइप करके लिखिए।' },
  te: { hi: `నమస్తే, నేను ${NAME}`, intro: 'మాట్లాడండి లేదా టైప్ చేయండి. నేను బకాయి జోడించగలను, ముందుగా ఎవరికి రిమైండర్ పంపాలో చెప్పగలను.', ph: 'ఇక్కడ టైప్ చేయండి…', idle: 'సిద్ధం', listening: 'వింటున్నాను… ఆపడానికి మైక్ నొక్కండి', thinking: 'ఆలోచిస్తున్నాను…', speaking: 'మాట్లాడుతున్నాను…',
    add: 'కొత్త బకాయి జోడించు', remind: 'ముందుగా ఎవరికి రిమైండర్ పంపాలి?', all: 'నా అన్ని బకాయిలు చూపించు', show: '{b} ను చూపించు', open: `${NAME} తెరవండి`, close: 'మూసివేయి', fresh: 'కొత్త చాట్', sound: 'వాయిస్ సమాధానాలు', mic: 'మాట్లాడండి', send: 'పంపు', play: 'వినండి', sim: 'కొనుగోలుదారు సమాధానం సిమ్యులేట్ చేయండి', sent: 'పంపబడింది', demo: 'డెమో: ఇంకా కొనుగోలుదారు ఫోన్‌కు ఏదీ వెళ్లదు.', entry: 'కొత్త ఎంట్రీ',
    f: ['కొనుగోలుదారు', 'మొత్తం', 'దేనికి', 'వాగ్దానం'], denied: 'మైక్రోఫోన్‌కు అనుమతి ఇచ్చి, మళ్లీ నొక్కండి. టైప్ కూడా చేయవచ్చు.', nomic: 'ఈ బ్రౌజర్‌లో వాయిస్ పనిచేయదు. దయచేసి టైప్ చేయండి.', fail: 'సర్వర్‌ను చేరుకోలేకపోయాం. మళ్లీ ప్రయత్నించండి.', stt: 'ఇప్పుడు Sarvam వాయిస్ వాడలేకపోయాం. మైక్ మళ్లీ నొక్కండి లేదా టైప్ చేయండి.', sarvam: 'Sarvam వాయిస్', browser: 'బ్రౌజర్ వాయిస్' },
  ta: { hi: `வணக்கம், நான் ${NAME}`, intro: 'பேசுங்கள் அல்லது தட்டச்சு செய்யுங்கள். நான் நிலுவையைச் சேர்க்கவும், முதலில் யாருக்கு நினைவூட்ட வேண்டும் என்று சொல்லவும் முடியும்.', ph: 'இங்கே தட்டச்சு செய்யுங்கள்…', idle: 'தயார்', listening: 'கேட்கிறேன்… நிறுத்த மைக்கை அழுத்துங்கள்', thinking: 'யோசிக்கிறேன்…', speaking: 'பேசுகிறேன்…',
    add: 'புதிய நிலுவையைச் சேர்', remind: 'முதலில் யாருக்கு நினைவூட்டல் அனுப்ப வேண்டும்?', all: 'என் எல்லா நிலுவைகளையும் காட்டு', show: '{b} ஐக் காட்டு', open: `${NAME} ஐத் திறக்கவும்`, close: 'மூடு', fresh: 'புதிய உரையாடல்', sound: 'குரல் பதில்கள்', mic: 'பேசுங்கள்', send: 'அனுப்பு', play: 'கேளுங்கள்', sim: 'வாங்குபவர் பதிலை உருவகப்படுத்து', sent: 'அனுப்பப்பட்டது', demo: 'டெமோ: இன்னும் வாங்குபவரின் தொலைபேசிக்கு எதுவும் செல்லாது.', entry: 'புதிய பதிவு',
    f: ['வாங்குபவர்', 'தொகை', 'எதற்கு', 'வாக்குறுதி'], denied: 'மைக்ரோஃபோனை அனுமதித்து, மீண்டும் அழுத்துங்கள். தட்டச்சும் செய்யலாம்.', nomic: 'இந்த உலாவியில் குரல் வேலை செய்யாது. தயவுசெய்து தட்டச்சு செய்யுங்கள்.', fail: 'சர்வரை அடைய முடியவில்லை. மீண்டும் முயலுங்கள்.', stt: 'இப்போது Sarvam குரலைப் பயன்படுத்த முடியவில்லை. மைக்கை மீண்டும் அழுத்துங்கள் அல்லது தட்டச்சு செய்யுங்கள்.', sarvam: 'Sarvam குரல்', browser: 'உலாவி குரல்' },
  kn: { hi: `ನಮಸ್ಕಾರ, ನಾನು ${NAME}`, intro: 'ಮಾತನಾಡಿ ಅಥವಾ ಟೈಪ್ ಮಾಡಿ. ನಾನು ಬಾಕಿ ಸೇರಿಸಬಲ್ಲೆ, ಮೊದಲು ಯಾರಿಗೆ ರಿಮೈಂಡರ್ ಕಳುಹಿಸಬೇಕು ಎಂದು ಹೇಳಬಲ್ಲೆ.', ph: 'ಇಲ್ಲಿ ಟೈಪ್ ಮಾಡಿ…', idle: 'ಸಿದ್ಧ', listening: 'ಕೇಳುತ್ತಿದ್ದೇನೆ… ನಿಲ್ಲಿಸಲು ಮೈಕ್ ಒತ್ತಿ', thinking: 'ಯೋಚಿಸುತ್ತಿದ್ದೇನೆ…', speaking: 'ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ…',
    add: 'ಹೊಸ ಬಾಕಿ ಸೇರಿಸಿ', remind: 'ಮೊದಲು ಯಾರಿಗೆ ರಿಮೈಂಡರ್ ಕಳುಹಿಸಬೇಕು?', all: 'ನನ್ನ ಎಲ್ಲಾ ಬಾಕಿಗಳನ್ನು ತೋರಿಸು', show: '{b} ಅವರನ್ನು ತೋರಿಸು', open: `${NAME} ತೆರೆಯಿರಿ`, close: 'ಮುಚ್ಚಿ', fresh: 'ಹೊಸ ಚಾಟ್', sound: 'ಧ್ವನಿ ಉತ್ತರಗಳು', mic: 'ಮಾತನಾಡಿ', send: 'ಕಳುಹಿಸಿ', play: 'ಕೇಳಿ', sim: 'ಖರೀದಿದಾರರ ಉತ್ತರ ಅನುಕರಿಸಿ', sent: 'ಕಳುಹಿಸಲಾಗಿದೆ', demo: 'ಡೆಮೊ: ಇನ್ನೂ ಖರೀದಿದಾರರ ಫೋನ್‌ಗೆ ಏನೂ ಹೋಗುವುದಿಲ್ಲ.', entry: 'ಹೊಸ ನಮೂದು',
    f: ['ಖರೀದಿದಾರ', 'ಮೊತ್ತ', 'ಯಾವುದಕ್ಕೆ', 'ಭರವಸೆ'], denied: 'ಮೈಕ್ರೋಫೋನ್‌ಗೆ ಅನುಮತಿ ನೀಡಿ, ಮತ್ತೆ ಒತ್ತಿ. ಟೈಪ್ ಕೂಡ ಮಾಡಬಹುದು.', nomic: 'ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಧ್ವನಿ ಕೆಲಸ ಮಾಡುವುದಿಲ್ಲ. ದಯವಿಟ್ಟು ಟೈಪ್ ಮಾಡಿ.', fail: 'ಸರ್ವರ್ ತಲುಪಲಾಗಲಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.', stt: 'ಈಗ Sarvam ಧ್ವನಿ ಬಳಸಲಾಗಲಿಲ್ಲ. ಮೈಕ್ ಮತ್ತೆ ಒತ್ತಿ ಅಥವಾ ಟೈಪ್ ಮಾಡಿ.', sarvam: 'Sarvam ಧ್ವನಿ', browser: 'ಬ್ರೌಸರ್ ಧ್ವನಿ' },
};
const TTSFAIL = {   // shown once when Sarvam's voice cannot be used and the browser voice takes over ({c} = the error code)
  en: 'Sarvam voice did not answer (code {c}), so I am using your browser’s voice.',
  hi: 'Sarvam आवाज़ नहीं मिली (कोड {c}), इसलिए ब्राउज़र की आवाज़ इस्तेमाल कर रहा हूँ।',
  te: 'Sarvam వాయిస్ స్పందించలేదు (కోడ్ {c}), అందుకే బ్రౌజర్ వాయిస్ వాడుతున్నాను.',
  ta: 'Sarvam குரல் பதிலளிக்கவில்லை (குறியீடு {c}), அதனால் உலாவியின் குரலைப் பயன்படுத்துகிறேன்.',
  kn: 'Sarvam ಧ್ವನಿ ಪ್ರತಿಕ್ರಿಯಿಸಲಿಲ್ಲ (ಕೋಡ್ {c}), ಆದ್ದರಿಂದ ಬ್ರೌಸರ್ ಧ್ವನಿ ಬಳಸುತ್ತಿದ್ದೇನೆ.' };
const MUTED = {     // shown once when voice replies are switched off
  en: 'Voice replies are off. Tap the speaker at the top to hear me.', hi: 'आवाज़ में जवाब बंद है। सुनने के लिए ऊपर स्पीकर दबाएँ।',
  te: 'వాయిస్ సమాధానాలు ఆఫ్‌లో ఉన్నాయి. వినడానికి పైన ఉన్న స్పీకర్ నొక్కండి.', ta: 'குரல் பதில்கள் அணைக்கப்பட்டுள்ளன. கேட்க மேலே உள்ள ஸ்பீக்கரை அழுத்துங்கள்.',
  kn: 'ಧ್ವನಿ ಉತ್ತರಗಳು ಆಫ್ ಆಗಿವೆ. ಕೇಳಲು ಮೇಲಿನ ಸ್ಪೀಕರ್ ಒತ್ತಿ.' };
const U = () => TXT[I18N.lang] || TXT.en;
const orb = (cls = '') => `<span class="sg-orb ${cls}" aria-hidden="true"><i></i><i></i></span>`;
const SPK = '<svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 4V5L8 9H4zM16.5 8.5a5 5 0 0 1 0 7"/></svg>';
const RESET = '<svg viewBox="0 0 24 24"><path d="M4 12a8 8 0 1 0 2.4-5.7M4 4v4h4"/></svg>';

const panel = document.createElement('aside');
panel.className = 'sg'; panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', NAME); panel.inert = true; panel.dataset.state = 'idle';
panel.innerHTML = `<header>${orb('s')}<div class="sg-id"><b>${NAME}</b><small id="sgStatus" aria-live="polite"></small></div>
  <button id="sgLang"></button><button id="sgSound">${SPK}</button><button id="sgReset">${RESET}</button><button id="sgClose">${I.close}</button></header>
  <div class="sg-body" id="sgBody"><div id="sgHello"></div><div id="sgLog" aria-live="polite"></div><div id="sgLive"></div></div>
  <form id="sgForm"><input id="sgText" autocomplete="off" enterkeyhint="send"><button class="sg-send">${I.send}</button><button type="button" class="sg-mic" id="sgMic">${I.voice}</button></form>`;
const scrim = document.createElement('div'); scrim.className = 'sg-scrim';
const fab = document.createElement('button'); fab.type = 'button'; fab.className = 'sg-fab'; fab.innerHTML = orb(); fab.hidden = true;
document.body.append(scrim, panel, fab);
const dock = $('#sageDock'); dock.innerHTML = orb();

let engine = 'browser', token = 0, busy = false, live = false, voice = false, last = {}, step = '';
let sound = store.get('dd_sage_sound') !== '0';
const refreshEngine = () => fetch('/api/config').then((r) => r.json()).then((c) => { engine = c.sarvam ? 'sarvam' : 'browser'; state(panel.dataset.state || 'idle'); }).catch(() => {});
let ready = refreshEngine(), ttsNoted = false, mutedNoted = false;

function state(s) { panel.dataset.state = s; $('#sgStatus').textContent = s === 'idle' ? U()[engine] : U()[s]; }
V.setup($('#sgMic'), state);
const down = () => { const b = $('#sgBody'); b.scrollTop = b.scrollHeight; };
function say(cls, text) { $('#sgHello').hidden = true; const p = document.createElement('p'); p.className = 'sg-msg ' + cls; p.textContent = text; $('#sgLog').append(p); down(); }

function hello() {
  const T = U(), top = window.DDData && DDData.byBuyer[0];
  const list = [T.add, T.remind, T.all, ...(top ? [T.show.replace('{b}', top.buyer)] : [])];
  $('#sgHello').innerHTML = `${orb('xl')}<h2>${T.hi}</h2><p>${T.intro}</p><div class="sg-ideas">${list.map((x) => `<button type="button" data-say="${esc(x)}">${esc(x)}</button>`).join('')}</div>`;
}
function labels() {
  const T = U(); V.sync(I18N.lang);
  $('#sgText').placeholder = T.ph; $('#sgLang').textContent = I18N.meta(I18N.next()).tag; $('#sgLang').hidden = I18N.allowed().length < 2;   // shows the language a tap will switch to
  for (const [id, k] of [['#sgSound', 'sound'], ['#sgReset', 'fresh'], ['#sgClose', 'close'], ['#sgMic', 'mic'], ['.sg-send', 'send']]) { $(id).setAttribute('aria-label', T[k]); $(id).title = T[k]; }
  $('#sgSound').setAttribute('aria-pressed', sound); dock.setAttribute('aria-label', T.open); fab.setAttribute('aria-label', T.open);
  hello(); state(panel.dataset.state);
}

function drawLive(r) {
  const T = U(), d = r.draft, m = r.reminder; let h = '';
  if (d) h += `<section class="sg-card"><b>${T.entry}</b><dl>${[d.buyer, d.amount ? inr(d.amount) : '', d.reason, d.date].map((v, i) => `<dt>${T.f[i]}</dt><dd>${esc(v || '—')}</dd>`).join('')}</dl></section>`;
  if (m) {
    const S = Shell.settings || {}, pay = !S.controls || S.controls.includeUpi;
    h += `<section class="sg-card"><p>${esc(m.text)}</p>${pay && S.upi ? `<code>UPI: ${esc(S.upi)}</code>` : ''}${pay && S.qr ? Shell.qrImg(S.qr) : ''}<div class="sg-row"><button type="button" data-act="play">${T.play}</button></div></section>`;
  }
  const btns = [...(r.opts || []).map((o) => o.label), ...(r.step === 'greet' ? [] : r.chips || [])];
  if (r.hint) h += `<p class="sg-hint">${esc(r.hint)}</p>`;
  h += `<div class="sg-row">${btns.map((x) => `<button type="button" data-say="${esc(x)}">${esc(x)}</button>`).join('')}</div>`;
  $('#sgLive').innerHTML = h; down();
}

function halt(keepMic) { token++; V.stop(); if (!keepMic) { V.Mic.close(); voice = false; } state('idle'); }

async function post(path, body = {}) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sid, lang: I18N.lang, speak: sound, ...body }) });
  if (!r.ok) throw new Error(r.status);
  return r.json();
}
async function postAudio(blob) {
  const fd = new FormData(); fd.append('sid', sid); fd.append('lang', I18N.lang); fd.append('speak', sound ? '1' : '0'); fd.append('file', blob, 'speech.wav');
  const r = await fetch('/api/voice', { method: 'POST', body: fd });
  if (!r.ok) { engine = 'browser'; throw new Error('stt'); }
  return r.json();
}

async function speak(lines, my, slow) {
  V.sync(I18N.lang, lines.join(' '));
  const jobs = engine === 'sarvam' ? lines.map((l) => V.fetchAudio(l)) : [];
  for (const [i, line] of lines.entries()) {
    if (my !== token) return;
    state('speaking');
    const url = jobs[i] && await jobs[i]; if (my !== token) return;
    if (url) { await V.playUrl(url, slow ? 0.85 : 1); continue; }
    if (engine === 'sarvam') {   // Sarvam was meant to speak but could not: say so once, re-check it, and use the browser voice for this line
      if (!ttsNoted) { ttsNoted = true; const c = V.lastError ? V.lastError.status : '?'; say('note', (TTSFAIL[I18N.lang] || TTSFAIL.en).replace('{c}', c)); }
      refreshEngine();
    }
    await V.speakBrowser(line, slow ? 0.7 : 1);
  }
}

// one turn: input is {text}, {audio}, {event} or null (mic tapped). starter = a dashboard button asked for it
async function turn(input, starter) {
  if (busy) return;
  halt(voice); const my = token; busy = true; state('thinking');
  if (input && input.text) say('me', input.text);
  let res;
  try {
    await ready;
    if (!live) {
      const s = await post('/api/start'); live = true;
      if (!input || (starter && s.resumed)) res = s;
    }
    if (!res) {
      if (!input) res = { ...last, say: [] };
      else if (input.audio) { res = await postAudio(input.audio); if (res.heard) say('me', res.heard); }
      else res = await post('/api/turn', input);
    }
  } catch (e) { busy = false; halt(); say('note', e.message === 'stt' ? U().stt : U().fail); return; }
  busy = false;
  await show(res, my);
}

async function show(res, my) {
  last = res; live = !(res.done || res.end); step = res.step || '';
  (res.say || []).forEach((l, i) => say(res.who && res.who[i] === 'buyer' ? 'buyer' : 'bot', l));
  drawLive(res);
  if (res.step === 'ask_rem' || res.who) { document.dispatchEvent(new Event('dd:changed')); Shell.refreshBell(); }
  if (my !== token) return;
  if (res.send) sendReminder(res.send);   // the owner said yes: send it (not awaited, so the voice goes on)
  if (sound) await speak(res.say || [], my, res.slow);   // typed, tapped or spoken: the reply is heard whenever voice replies are on
  else if (!mutedNoted && (res.say || []).length) { mutedNoted = true; say('note', MUTED[I18N.lang] || MUTED.en); }
  if (my !== token) return;
  if (res.step === 'ask_phone') { voice = false; $('#sgText').focus({ preventScroll: true }); }   // a phone number is typed, never spoken
  if (!voice || !live) { halt(); return; }
  const sarvam = engine === 'sarvam';
  if (!sarvam && !V.hasSR) { halt(); say('note', U().nomic); return; }
  const heard = sarvam ? await V.hearSarvam(res) : await V.hearBrowser(res.minWords);
  if (my !== token || heard.event === 'aborted') return;
  if (['not-allowed', 'service-not-allowed', 'audio-capture', 'network', 'error', 'unsupported'].includes(heard.event)) { halt(); say('note', heard.event === 'not-allowed' ? U().denied : U().nomic); return; }
  turn(heard);
}

// the owner said yes: the server sends the reminder the same way the Invoices page does (WhatsApp when connected, else the chat)
async function sendReminder(job) {
  const T = (k) => U()[k] || TXT.en[k];
  try {
    const r = await post('/api/invoices/remind', { id: job.id, tone: job.tone });
    say('bot', { whatsapp: T('sentWa'), demo: T('sentDemo'), no_phone: T('noPhone') }[r.via] || T('sentChat'));
  } catch { say('note', T('sendFail')); }
}

// must run directly inside a tap: phones only allow the mic and sound that way
async function startVoice(input, starter) {
  if (busy) return;
  halt(); voice = true; V.sync(I18N.lang); V.unlockAudio();
  const my = token;
  if (engine === 'sarvam') {
    try { await V.Mic.open(); } catch (e) { voice = false; say('note', e && e.name === 'NotAllowedError' ? U().denied : U().nomic); if (input) turn(input, starter); return; }
  }
  if (my !== token) return;
  turn(input, starter);
}

// ---- open / close. Wide screens: the dashboard moves left. Small screens: Sage slides over it, and Back closes it ----
const root = document.documentElement, small = matchMedia('(max-width: 1099px)');
const isOpen = () => root.classList.contains('sage-open');
function open() {
  endIntro(); if (isOpen()) return;
  ready = refreshEngine();
  root.classList.add('sage-open'); panel.inert = false; fab.hidden = true; labels(); fit();
  if (small.matches) history.pushState({ sage: 1 }, '');
  $('#sgClose').focus({ preventScroll: true });
}
function shut(fromBack) {
  if (!isOpen()) return;
  halt(); root.classList.remove('sage-open'); panel.inert = true; fab.hidden = dockSeen;
  if (!fromBack && history.state && history.state.sage) history.back();
}
function fit() {   // keep the input above the phone keyboard
  const v = window.visualViewport; if (!v) return;
  panel.style.setProperty('--vh', v.height + 'px'); panel.style.setProperty('--vt', v.offsetTop + 'px');
}
if (window.visualViewport) { visualViewport.addEventListener('resize', fit); visualViewport.addEventListener('scroll', fit); }
addEventListener('popstate', () => shut(true));
addEventListener('keydown', (e) => { if (e.key === 'Escape') shut(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) halt(); });
dock.onclick = fab.onclick = open; scrim.onclick = $('#sgClose').onclick = () => shut();
$('#sgMic').onclick = () => {
  if (step === 'ask_phone' && !voice) { say('note', U().typeNumber || TXT.en.typeNumber); return; }
  if (voice) halt(); else startVoice(null);
};
$('#sgForm').onsubmit = (e) => { e.preventDefault(); const t = $('#sgText').value.trim(); if (!t || busy) return; $('#sgText').value = ''; halt(); V.unlockAudio(); turn({ text: t }); };
$('#sgSound').onclick = () => { sound = !sound; store.set('dd_sage_sound', sound ? '1' : '0'); $('#sgSound').setAttribute('aria-pressed', sound); if (!sound && panel.dataset.state === 'speaking') halt(); };
$('#sgReset').onclick = async () => {
  if (busy) return; halt(); $('#sgLog').innerHTML = $('#sgLive').innerHTML = ''; $('#sgHello').hidden = false; last = {}; live = false;
  try { await post('/api/turn', { text: 'Start over' }); /* the server understands this in every language */ } catch { /* next message reports it */ }
};
$('#sgLang').onclick = () => { const b = $('#' + I18N.next()); if (b) b.click(); };   // next language among the ones this person picked
new MutationObserver(() => { halt(); live = false; $('#sgLive').innerHTML = ''; labels(); }).observe(root, { attributeFilter: ['lang'] });
panel.addEventListener('click', async (e) => {
  const b = e.target.closest('[data-say], [data-act]'); if (!b || busy) return;
  if (b.dataset.say) { const x = { text: b.dataset.say }; V.unlockAudio(); turn(x); return; }
  V.unlockAudio(); halt();
  const my = token;
  if (b.dataset.act === 'play') { await speak([last.reminder.text], my); if (my === token) state('idle'); return; }
});
// dashboard buttons: Add due (speak) and Send reminder / Remind (read)
document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-sage]'); if (!a) return;
  e.preventDefault(); open();
  if (a.dataset.sage === 'add') startVoice({ text: U().add }, true); else { halt(); turn({ text: U().remind }, true); }
});

let dockSeen = true;
new IntersectionObserver(([x]) => { dockSeen = x.isIntersecting; fab.hidden = dockSeen || isOpen(); }).observe(dock);

// ---- opening jump: up to the middle, say hello, then settle above "Updated" ----
let flyer = null;
function endIntro() { if (flyer) { flyer.remove(); flyer = null; } dock.classList.remove('away'); }
async function intro() {
  if (DDPrefs.motionOff() || !dock.animate) return;
  dock.classList.add('away');
  await new Promise((r) => setTimeout(r, 900));
  if (isOpen() || !dock.classList.contains('away')) return endIntro();
  flyer = document.createElement('button'); flyer.type = 'button'; flyer.className = 'sg-flyer'; flyer.setAttribute('aria-label', U().open);
  flyer.innerHTML = `<span class="sg-say">${esc(U().hi)}</span>${orb('happy')}`; flyer.onclick = open; document.body.append(flyer);
  const el = flyer, m = $('.main').getBoundingClientRect(), x = m.left + m.width / 2 - 42, y = innerHeight / 2 - 42;
  const at = (px, py, s = '1') => `translate(${px}px, ${py}px) scale(${s})`;
  const run = (frames, ms) => el.animate(frames, { duration: ms, fill: 'forwards', easing: 'cubic-bezier(.3,.7,.3,1)' }).finished.catch(() => {});
  await run([{ transform: at(x, innerHeight) }, { transform: at(x, y - 70, '.92,1.1'), offset: 0.55 }, { transform: at(x, y + 8, '1.14,.86'), offset: 0.75 }, { transform: at(x, y - 18), offset: 0.88 }, { transform: at(x, y) }], 950);
  el.classList.add('talk'); await new Promise((r) => setTimeout(r, 1500)); el.classList.remove('talk');
  if (flyer !== el) return;
  const d = dock.getBoundingClientRect(), tx = d.left + d.width / 2 - 42, ty = d.top + d.height / 2 - 42;
  await run([{ transform: at(x, y) }, { transform: at((x + tx) / 2, Math.min(y, ty) - 60), offset: 0.5 }, { transform: at(tx, ty, String(d.width / 84)) }], 750);
  endIntro();
}

labels();
if (new URLSearchParams(location.search).has('sage')) { history.replaceState(null, '', '/'); open(); } else intro();
})();
