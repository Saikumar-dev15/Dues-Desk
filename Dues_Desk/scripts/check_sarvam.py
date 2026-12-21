#!/usr/bin/env python3
"""Is Sarvam voice really working with YOUR key and credits? Run this once; it prints the exact reason when it is not.

    python scripts/check_sarvam.py              # speaks one short sentence in each of the 5 languages (about 100 characters of credit in total)
    python scripts/check_sarvam.py --lang hi    # only Hindi
    python scripts/check_sarvam.py --save       # also writes the audio to scripts/sarvam_test_<lang>.<codec> so you can listen to it

It uses the same code and the same .env as the app (SARVAM_API_KEY, SARVAM_TTS_MODEL, SARVAM_TTS_SPEAKER, ...).
"""
import argparse
import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv  # type: ignore
    load_dotenv(ROOT / '.env')
except ImportError:
    pass

from sarvam import LANG, Sarvam, SarvamError  # noqa: E402

PHRASE = {'en': 'Hello, I am Sage.', 'hi': 'नमस्ते, मैं सेज हूँ।', 'te': 'నమస్తే, నేను సేజ్.', 'ta': 'வணக்கம், நான் சேஜ்.', 'kn': 'ನಮಸ್ಕಾರ, ನಾನು ಸೇಜ್.'}
HINT = {
    401: 'The key is wrong or was revoked. Copy it again from dashboard.sarvam.ai into SARVAM_API_KEY in .env (no quotes, no spaces).',
    403: 'The key is not allowed to do this, or the credits are used up. Check the balance and the key on dashboard.sarvam.ai.',
    400: 'Sarvam refused the request itself (see the message). Usually a wrong SARVAM_TTS_MODEL or SARVAM_TTS_SPEAKER for that model.',
    422: 'Sarvam refused a field in the request (see the message). Usually a wrong SARVAM_TTS_MODEL or SARVAM_TTS_SPEAKER for that model.',
    429: 'Too many requests, or no credits left. Wait a minute and try again; check the balance on dashboard.sarvam.ai.',
    0: 'Could not reach api.sarvam.ai at all: check the internet connection, a firewall, or a proxy.',
}


async def main(langs, save):
    sv = Sarvam(ROOT / '.cache' / 'tts')
    print(f'key        : {"set (ends ..." + sv.key[-4:] + ")" if sv.key else "MISSING: add SARVAM_API_KEY=... to .env, then restart"}')
    print(f'endpoint   : {sv.base}\nTTS model  : {sv.tts_model}, speaker {sv.speaker["hi"]}, codec {sv.codec}')
    if not sv.key:
        return 1
    await sv.start()
    bad = 0
    try:
        for lang in langs:
            t = time.perf_counter()
            try:
                audio = await sv.speak(PHRASE[lang], lang)
                ms = round((time.perf_counter() - t) * 1000)
                print(f'  [{lang}] OK    {len(audio):>7,} bytes in {ms} ms')
                if save:
                    out = ROOT / 'scripts' / f'sarvam_test_{lang}.{sv.codec}'
                    out.write_bytes(audio)
                    print(f'        saved {out.name}')
            except SarvamError as e:
                bad += 1
                print(f'  [{lang}] FAIL  HTTP {e.status}: {e.message}')
                print(f'        -> {HINT.get(e.status, "See the message above; if it is unclear, send it to whoever supports your Sarvam plan.")}')
    finally:
        await sv.close()
    print('\nAll good: Sarvam voice works with this key.' if not bad else f'\n{bad} of {len(langs)} failed. Sage falls back to the browser voice until this is fixed.')
    return 1 if bad else 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--lang', choices=sorted(LANG), help='test one language only')
    ap.add_argument('--save', action='store_true')
    a = ap.parse_args()
    sys.exit(asyncio.run(main([a.lang] if a.lang else list(LANG), a.save)))
