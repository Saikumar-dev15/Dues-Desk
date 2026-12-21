"""Sarvam AI client for Dues Desk: speech-to-text (Saaras) and text-to-speech (Bulbul).

Speed features
  * one shared HTTP client with keep-alive (no TLS handshake on every turn)
  * TTS results cached in memory (repeated prompts cost 0 ms and 0 credits while the server runs)
  * nothing is saved to disk: voice lives in memory only, so no audio of a buyer's words is ever stored
  * identical TTS requests that are already running are shared (de-duplicated)
  * TTS for the next reply starts on the server the moment the reply is known
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import time
from collections import OrderedDict
from pathlib import Path

import httpx #type: ignore 

log = logging.getLogger('dues-desk.sarvam')
LANG = {'hi': 'hi-IN', 'en': 'en-IN', 'te': 'te-IN', 'ta': 'ta-IN', 'kn': 'kn-IN'}
TTS_WORD = {'hi': 'रुपये', 'en': 'rupees', 'te': 'రూపాయలు', 'ta': 'ரூபாய்', 'kn': 'ರೂಪಾಯಿ'}
SOUTH = ('te', 'ta', 'kn')  # understood through English: the microphone model translates them (see lang_south.py)
MIME = {'mp3': 'audio/mpeg', 'wav': 'audio/wav'}


class SarvamError(Exception):
    def __init__(self, status, message):
        super().__init__(f'Sarvam {status}: {message}')
        self.status, self.message = status, message


def _env(name, default=''):
    return (os.getenv(name) or default).strip()


def tts_text(text, lang):
    """Make text friendlier for speech: ₹25,000 -> 25,000 rupees, drop emoji and symbols."""
    word = TTS_WORD.get(lang, 'rupees')
    text = re.sub(r'₹\s?([\d,]+(?:\.\d+)?)', rf'\1 {word}', text)
    text = re.sub(r'[✓✔⚠■▶🎤]+', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()[:900]


class Sarvam:
    def __init__(self, cache_dir):
        self.key = _env('SARVAM_API_KEY')
        self.base = _env('SARVAM_BASE_URL', 'https://api.sarvam.ai').rstrip('/')
        self.stt_model = _env('SARVAM_STT_MODEL', 'saaras:v4')
        self.tts_model = _env('SARVAM_TTS_MODEL', 'bulbul:v3')
        speaker = _env('SARVAM_TTS_SPEAKER', 'shubh')
        self.speaker = {l: _env(f'SARVAM_TTS_SPEAKER_{l.upper()}', speaker) for l in LANG}  # e.g. SARVAM_TTS_SPEAKER_TE
        self.pace = float(_env('SARVAM_TTS_PACE', '1.05'))
        self.codec = _env('SARVAM_TTS_CODEC', 'mp3')  # mp3 is ~4x smaller than wav, so it downloads faster
        self.rate = int(_env('SARVAM_TTS_SAMPLE_RATE', '22050'))
        self.stt_mode = {'hi': _env('SARVAM_STT_MODE_HI', 'codemix'), 'en': _env('SARVAM_STT_MODE_EN', 'transcribe'),
                         **{l: _env(f'SARVAM_STT_MODE_{l.upper()}', 'translate') for l in SOUTH}}  # speak Telugu/Tamil/Kannada -> English text for the parser
        self.translate_model = _env('SARVAM_TRANSLATE_MODEL', 'sarvam-translate:v1')
        self._auth_fail_until = 0.0  # after a 401/403 Sarvam is paused for AUTH_PAUSE seconds, then tried again (one bad answer must not silence voice until a restart)
        self.cache_dir = Path(cache_dir)
        self.mem = OrderedDict()
        self.mem_max = 400
        self.inflight = {}
        self.client = None
        self.sem = None

    AUTH_PAUSE = 60
    TTS_TIMEOUT = httpx.Timeout(8.0, connect=4.0)  # a spoken reply that takes longer than this is not worth waiting for

    # ---------- lifecycle ----------
    @property
    def disabled_reason(self):
        if not self.key:
            return 'no_key'
        return 'invalid_key' if time.monotonic() < self._auth_fail_until else None

    @property
    def enabled(self):
        return self.disabled_reason is None

    async def start(self):
        if self.client is not None:
            return
        self.sem = asyncio.Semaphore(6)
        self.client = httpx.AsyncClient(
            base_url=self.base,
            headers={'api-subscription-key': self.key},
            timeout=httpx.Timeout(20.0, connect=6.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=60),
        )
        if self.key and self.base.startswith('https'):
            asyncio.ensure_future(self._warm())

    async def _warm(self):
        """Open the HTTPS connection now (costs no credits): the first spoken reply then skips the ~0.2-0.4 s TLS handshake."""
        try:
            await self.client.get('/', timeout=httpx.Timeout(4.0))
        except Exception:  # noqa: BLE001  (best effort only)
            pass

    async def close(self):
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    # ---------- low-level request with a polite retry ----------
    async def _post(self, path, retries=1, timeout=None, **kw):
        last = None
        if timeout is not None:
            kw['timeout'] = timeout
        for attempt in range(retries + 1):
            try:
                r = await self.client.post(path, **kw)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last = SarvamError(0, f'network: {type(e).__name__}')
            else:
                if r.status_code == 200:
                    self._auth_fail_until = 0.0
                    return r
                try:
                    detail = r.json()
                    detail = (detail.get('error') or {}).get('message') or detail.get('detail') or str(detail)
                except Exception:
                    detail = r.text[:200]
                last = SarvamError(r.status_code, str(detail)[:300])
                if r.status_code in (401, 403):
                    self._auth_fail_until = time.monotonic() + self.AUTH_PAUSE
                    log.error('Sarvam answered HTTP %s: %s. Check SARVAM_API_KEY and your credits. Browser voice is used for %ss, then Sarvam is tried again.',
                              r.status_code, last.message, self.AUTH_PAUSE)
                    raise last
                if r.status_code not in (429, 500, 502, 503, 504):
                    raise last
            if attempt < retries:
                await asyncio.sleep(0.5 * (attempt + 1))
        raise last

    # ---------- speech to text ----------
    async def transcribe(self, audio, lang, keyterms=None, filename='speech.wav', content_type='audio/wav'):
        data = {'model': self.stt_model, 'mode': self.stt_mode[lang], 'language_code': LANG[lang]}
        terms = [t[:64] for t in (keyterms or []) if t][:50]
        if terms:
            data['keyterms'] = json.dumps(terms, ensure_ascii=False)
        files = {'file': (filename or 'speech.wav', audio, content_type or 'audio/wav')}
        try:
            r = await self._post('/speech-to-text', data=data, files=files)
        except SarvamError as e:
            if e.status != 400 or 'keyterms' not in data:
                raise
            data.pop('keyterms')  # model rejected keyterms: retry plain
            r = await self._post('/speech-to-text', data=data, files=files)
        j = r.json()
        return {'text': (j.get('transcript') or '').strip(), 'language': j.get('language_code')}

    # ---------- translate typed Telugu / Tamil / Kannada into English for the parser ----------
    async def translate(self, text, lang):
        """Sarvam Translate: te / ta / kn text -> English. (Request shape follows Sarvam's public docs; not run against a live key here,
        so if it answers 400 check SARVAM_TRANSLATE_MODEL.)"""
        body = {'input': text[:900], 'source_language_code': LANG[lang], 'target_language_code': 'en-IN', 'model': self.translate_model}
        r = await self._post('/translate', json=body)
        return (r.json().get('translated_text') or text).strip()

    # ---------- text to speech (cached) ----------
    def _key(self, text, lang):
        raw = f'{self.tts_model}|{self.speaker[lang]}|{lang}|{self.pace}|{self.codec}|{self.rate}|{text}'
        return hashlib.sha1(raw.encode('utf-8')).hexdigest()

    def _remember(self, key, audio):
        self.mem[key] = audio
        self.mem.move_to_end(key)
        while len(self.mem) > self.mem_max:
            self.mem.popitem(last=False)

    @property
    def mime(self):
        return MIME.get(self.codec, 'audio/wav')

    async def speak(self, text, lang):
        """Returns audio bytes for text. Never calls Sarvam twice for the same sentence."""
        text = tts_text(text, lang)
        if not text:
            raise SarvamError(400, 'empty text')
        key = self._key(text, lang)
        if key in self.mem:
            self.mem.move_to_end(key)
            return self.mem[key]
        task = self.inflight.get(key)
        if task is None:
            task = asyncio.ensure_future(self._synth(key, text, lang))
            self.inflight[key] = task
            task.add_done_callback(lambda t, k=key: (self.inflight.pop(k, None), t.cancelled() or t.exception()))
        return await asyncio.shield(task)

    def prefetch(self, text, lang):
        """Fire and forget: start synthesising now so the browser finds it ready."""
        if not self.enabled or self.client is None:
            return
        fut = asyncio.ensure_future(self.speak(text, lang))
        fut.add_done_callback(lambda t: t.cancelled() or t.exception())

    async def _synth(self, key, text, lang):
        code = LANG[lang]
        body = {'text': text, 'language_code': code, 'target_language_code': code, 'model': self.tts_model,
                'speaker': self.speaker[lang], 'pace': self.pace, 'speech_sample_rate': self.rate,
                'output_audio_codec': self.codec, 'enable_preprocessing': True}
        async with self.sem:
            try:
                r = await self._post('/text-to-speech', json=body, timeout=self.TTS_TIMEOUT)
            except SarvamError as e:
                if e.status == 400 and self.codec != 'wav':
                    log.warning('TTS rejected %s (%s); switching to wav', self.codec, e.message)
                    self.codec = 'wav'
                    body.pop('output_audio_codec')
                    r = await self._post('/text-to-speech', json=body, timeout=self.TTS_TIMEOUT)
                    key = self._key(text, lang)
                else:
                    raise
        audios = r.json().get('audios') or []
        if not audios:
            raise SarvamError(502, 'no audio returned')
        audio = base64.b64decode(''.join(audios))
        self._remember(key, audio)
        return audio
