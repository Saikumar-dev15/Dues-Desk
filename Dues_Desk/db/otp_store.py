"""OTP storage in Redis (login codes, sign-up codes, password-reset codes) + the request rate limits.

Why Redis and not PostgreSQL for this: a code must work ONCE, a wrong guess must count EXACTLY once, and a phone may get only 3 codes
per 10 minutes. With "read the table, decide in Python, write the table" two requests that arrive together both read the old state and both
pass (we measured it: one code logged in 3 times, 20 wrong guesses were all counted as 'only a few', 5 SMS went out where 3 are allowed).
Here every decision is made INSIDE Redis by one Lua script, and Redis runs one script at a time, so there is no gap to slip through.
Codes expire by themselves (TTL), so there is nothing to clean up.

REDIS_URL           redis://:password@host:6379/0   (rediss:// for TLS). Empty -> this module is off and db/auth.py keeps using the
                    old PostgreSQL table auth_otps (fine for a laptop / the test-suite, NOT for real users on several workers)
REDIS_PREFIX        key prefix, default "dd"
REDIS_MAX_CONNECTIONS  per worker process, default 50
OTP_LIMIT_PHONE_10MIN / OTP_LIMIT_PHONE_DAY / OTP_LIMIT_IP_HOUR   3 / 10 / 20 (same numbers the PostgreSQL version used)

Keys (every one has a TTL, so Redis never fills up with old data):
  dd:otp:<purpose>:<phone>   hash  {h: HMAC of the code, a: wrong guesses so far}     lives OTP_MINUTES
  dd:rl:phone:<phone>        zset  one entry per code sent to this phone (score = time)  lives 24 h
  dd:rl:ip:<ip>              zset  one entry per code requested from this IP             lives 1 h

If Redis is unreachable the functions raise OtpUnavailable and the person is told to try again (HTTP 503). We deliberately do NOT fall
back to PostgreSQL in that case: half the codes would live in one place and half in the other, and the races above would be back.
Password sign-in and everyone who is already logged in keep working, because sessions stay in PostgreSQL.
Single Redis node / managed Redis (Upstash, Redis Cloud, Render, ElastiCache non-cluster). Not written for Redis Cluster (keys of one script
would sit in different slots).
"""
import asyncio
import logging
import os
import uuid

import redis.asyncio as aioredis  # type: ignore
from redis import exceptions as rexc  # type: ignore

log = logging.getLogger('dues-desk.otp')

PREFIX = (os.getenv('REDIS_PREFIX') or 'dd').strip()
PHONE_SHORT_LIMIT = int(os.getenv('OTP_LIMIT_PHONE_10MIN') or 3)
PHONE_DAY_LIMIT = int(os.getenv('OTP_LIMIT_PHONE_DAY') or 10)
IP_LIMIT = int(os.getenv('OTP_LIMIT_IP_HOUR') or 20)
SHORT_WINDOW, DAY_WINDOW, IP_WINDOW = 600, 86400, 3600

_client = None
_issue = _verify = None


class OtpUnavailable(Exception):
    """Redis did not answer. The caller turns this into a 503 and the person tries again."""


class RateLimited(Exception):
    def __init__(self, which, retry_after):
        super().__init__(which)
        self.which, self.retry_after = which, max(1, int(retry_after))


# ---- the two scripts. Redis runs a script start to finish before it looks at the next command: that is the whole trick. ----

# KEYS: 1 otp hash, 2 phone zset, 3 ip zset
# ARGV: 1 code hash, 2 otp ttl s, 3 unique id, 4 ip ('' = no ip limit), 5 phone short limit, 6 phone day limit, 7 ip limit,
#       8 short window s, 9 day window s, 10 ip window s
_ISSUE = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
local short_w, day_w, ip_w = tonumber(ARGV[8]), tonumber(ARGV[9]), tonumber(ARGV[10])

redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now - day_w)
local day_n = redis.call('ZCARD', KEYS[2])
local short_n = redis.call('ZCOUNT', KEYS[2], now - short_w, '+inf')
if short_n >= tonumber(ARGV[5]) then
  local first = redis.call('ZRANGEBYSCORE', KEYS[2], now - short_w, '+inf', 'WITHSCORES', 'LIMIT', 0, 1)
  return {0, 'phone', math.ceil(tonumber(first[2]) + short_w - now)}
end
if day_n >= tonumber(ARGV[6]) then
  local first = redis.call('ZRANGE', KEYS[2], 0, 0, 'WITHSCORES')
  return {0, 'phone_day', math.ceil(tonumber(first[2]) + day_w - now)}
end
if ARGV[4] ~= '' then
  redis.call('ZREMRANGEBYSCORE', KEYS[3], '-inf', now - ip_w)
  if redis.call('ZCARD', KEYS[3]) >= tonumber(ARGV[7]) then
    local first = redis.call('ZRANGE', KEYS[3], 0, 0, 'WITHSCORES')
    return {0, 'ip', math.ceil(tonumber(first[2]) + ip_w - now)}
  end
  redis.call('ZADD', KEYS[3], now, ARGV[3])
  redis.call('EXPIRE', KEYS[3], ip_w)
end

redis.call('ZADD', KEYS[2], now, ARGV[3])
redis.call('EXPIRE', KEYS[2], day_w)
redis.call('DEL', KEYS[1])                                   -- a new code kills the previous one
redis.call('HSET', KEYS[1], 'h', ARGV[1], 'a', 0)
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
return {1, '', 0}
"""

# KEYS: 1 otp hash.  ARGV: 1 hash of the code that was typed, 2 max wrong guesses
# The stored value is an HMAC under the server secret, so comparing it with == cannot leak anything useful through timing.
_VERIFY = """
local stored = redis.call('HGET', KEYS[1], 'h')
if not stored then return {'expired', 0} end
local max = tonumber(ARGV[2])
local attempts = tonumber(redis.call('HGET', KEYS[1], 'a') or '0')
if attempts >= max then return {'locked', 0} end
if stored == ARGV[1] then
  redis.call('DEL', KEYS[1])                                 -- used up: the same code can never work twice
  return {'ok', 0}
end
attempts = redis.call('HINCRBY', KEYS[1], 'a', 1)
return {'wrong', max - attempts}
"""


def enabled():
    return bool((os.getenv('REDIS_URL') or '').strip())


def _connect():
    global _client, _issue, _verify
    if _client is None:
        _client = aioredis.from_url(os.environ['REDIS_URL'].strip(), decode_responses=True, socket_timeout=2, socket_connect_timeout=2,
                                    health_check_interval=30, max_connections=int(os.getenv('REDIS_MAX_CONNECTIONS') or 50))
        _issue, _verify = _client.register_script(_ISSUE), _client.register_script(_VERIFY)
    return _client


def _k(*parts):
    return ':'.join((PREFIX,) + parts)


async def start():
    """Called once at start-up. Never raises: a Redis that is down at boot must not take the whole app (password sign-in, dues) down."""
    if not enabled():
        return False
    try:
        await ping()
        log.info('otp store: Redis is ready')
        return True
    except OtpUnavailable:
        log.error('otp store: Redis is NOT reachable (REDIS_URL is set). Mobile-code sign-in will answer 503 until it is back.')
        return False


async def ping():
    try:
        return bool(await _connect().ping())
    except (rexc.RedisError, OSError, asyncio.TimeoutError) as e:
        raise OtpUnavailable(str(e)) from e


async def close():
    global _client, _issue, _verify
    if _client is not None:
        try:
            await _client.aclose()
        except Exception:  # noqa: BLE001  (shutting down: nothing useful to do with an error)
            pass
    _client = _issue = _verify = None


async def issue(phone, purpose, ip, code_hash, ttl_seconds):
    """Rate-limit and store ONE new code, atomically. Raises RateLimited (nothing stored) or OtpUnavailable."""
    _connect()
    try:
        ok, which, retry = await _issue(
            keys=[_k('otp', purpose, phone), _k('rl', 'phone', phone), _k('rl', 'ip', ip or '-')],
            args=[code_hash, int(ttl_seconds), uuid.uuid4().hex, ip or '', PHONE_SHORT_LIMIT, PHONE_DAY_LIMIT, IP_LIMIT,
                  SHORT_WINDOW, DAY_WINDOW, IP_WINDOW])
    except (rexc.RedisError, OSError, asyncio.TimeoutError) as e:
        log.error('otp store: issue failed: %s', e)
        raise OtpUnavailable(str(e)) from e
    if int(ok) != 1:
        raise RateLimited(which, retry)


async def verify(phone, purpose, code_hash, max_attempts):
    """Check one typed code. Returns (None, 0) when right (and it is used up), else (error, tries_left) with the same error names
    the PostgreSQL version used: code_expired | too_many_attempts | wrong_code."""
    _connect()
    try:
        status, left = await _verify(keys=[_k('otp', purpose, phone)], args=[code_hash, int(max_attempts)])
    except (rexc.RedisError, OSError, asyncio.TimeoutError) as e:
        log.error('otp store: verify failed: %s', e)
        raise OtpUnavailable(str(e)) from e
    if status == 'ok':
        return None, 0
    if status == 'wrong':
        return 'wrong_code', max(0, int(left))
    if status == 'locked':
        return 'too_many_attempts', 0
    return 'code_expired', 0
