"""Sage voice, server side: what happens when Sarvam answers badly, and that credits are not spent on replies nobody will hear."""
import asyncio
import time

import httpx  # type: ignore
import pytest  # type: ignore

import sarvam as S

OK_AUDIO = {'request_id': 'x', 'audios': ['UklGRg==']}   # any base64 will do


def fake(handler):
    sv = S.Sarvam('/tmp/dd-test-tts')
    sv.key = 'test-key'
    sv.client = httpx.AsyncClient(base_url='http://sarvam.test', transport=httpx.MockTransport(handler))
    return sv


def run(coro):
    return asyncio.run(coro)


def test_one_403_pauses_sarvam_for_a_minute_and_then_it_is_tried_again(monkeypatch):
    answers = iter([httpx.Response(403, json={'error': {'message': 'forbidden'}}), httpx.Response(200, json=OK_AUDIO)])
    sv = fake(lambda req: next(answers))

    async def go():
        sv.sem = asyncio.Semaphore(4)   # start() makes this inside the app's event loop
        with pytest.raises(S.SarvamError) as e:
            await sv.speak('hello', 'en')
        assert e.value.status == 403
        assert sv.enabled is False and sv.disabled_reason == 'invalid_key'     # browser voice meanwhile
        t0 = time.monotonic()
        monkeypatch.setattr(S.time, 'monotonic', lambda: t0 + S.Sarvam.AUTH_PAUSE + 1)
        assert sv.enabled is True and sv.disabled_reason is None               # one bad answer no longer silences Sage until a restart
        assert await sv.speak('hello again', 'en')                             # and it works again
        await sv.client.aclose()
    run(go())


def test_no_key_means_browser_voice():
    sv = S.Sarvam('/tmp/dd-test-tts')
    sv.key = ''
    assert sv.enabled is False and sv.disabled_reason == 'no_key'


def test_speech_waits_at_most_8_seconds_so_the_browser_voice_can_take_over():
    seen = {}

    def handler(req):
        seen['timeout'] = req.extensions['timeout']
        return httpx.Response(200, json=OK_AUDIO)
    sv = fake(handler)

    async def go():
        sv.sem = asyncio.Semaphore(4)
        await sv.speak('a short sentence', 'en')
        await sv.client.aclose()
    run(go())
    assert seen['timeout']['read'] == 8.0 and seen['timeout']['connect'] == 4.0


@pytest.fixture()
def sarvam_with(app_module, monkeypatch):
    """The app's own Sarvam object, pointed at a fake server (no network, no credits)."""
    def install(handler):
        monkeypatch.setattr(app_module.sarvam, 'key', 'test-key')
        monkeypatch.setattr(app_module.sarvam, 'client', httpx.AsyncClient(base_url='http://sarvam.test', transport=httpx.MockTransport(handler)))
        monkeypatch.setattr(app_module.sarvam, '_auth_fail_until', 0.0)
    return install


def test_a_reply_nobody_will_hear_costs_no_credits(client, app_module, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module.sarvam, 'prefetch', lambda text, lang: calls.append(text))
    muted = client.post('/api/start', json={'sid': 'mute-1', 'lang': 'en', 'speak': False}).json()
    assert muted['say'] and calls == []                       # voice replies off in the page: nothing is synthesised
    loud = client.post('/api/start', json={'sid': 'loud-1', 'lang': 'en'}).json()
    assert loud['say'] and len(calls) == len(loud['say'])     # default (and speak: true): every line is synthesised


def test_a_failed_voice_request_tells_the_page_why(client, sarvam_with):
    sarvam_with(lambda req: httpx.Response(422, json={'detail': 'speaker not valid for this model'}))
    line = client.post('/api/start', json={'sid': 'err-1', 'lang': 'en', 'speak': False}).json()['say'][0]
    r = client.get('/api/tts', params={'text': line, 'lang': 'en'})
    assert r.status_code == 502
    assert r.json()['error'] == 'tts_failed' and r.json()['status'] == 422 and 'speaker' in r.json()['message']


def test_a_sentence_the_server_never_said_is_still_refused(client, sarvam_with):
    sarvam_with(lambda req: httpx.Response(200, json=OK_AUDIO))
    assert client.get('/api/tts', params={'text': 'burn my credits please', 'lang': 'en'}).status_code == 403
