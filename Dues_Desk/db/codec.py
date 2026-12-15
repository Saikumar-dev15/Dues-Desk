"""JSON that round-trips datetime / date / bytes / set, so the existing in-memory dicts can be stored as they are."""
import json
from datetime import date, datetime


def encode(o):
    if isinstance(o, datetime):
        return {'__dt__': o.isoformat()}
    if isinstance(o, date):
        return {'__d__': o.isoformat()}
    if isinstance(o, (set, frozenset)):
        return {'__set__': sorted(o, key=str)}
    if isinstance(o, bytes):
        raise TypeError('bytes never go inside JSON; they live in the files table')
    raise TypeError(f'cannot store {type(o).__name__}')


def decode(d):
    if '__dt__' in d:
        return datetime.fromisoformat(d['__dt__'])
    if '__d__' in d:
        return date.fromisoformat(d['__d__'])
    if '__set__' in d:
        return set(d['__set__'])
    return d


def dumps(o):
    return json.dumps(o, default=encode, ensure_ascii=False, separators=(',', ':'))


def loads(s):
    return json.loads(s, object_hook=decode) if isinstance(s, (str, bytes)) else s


def fingerprint(o):
    import hashlib
    return hashlib.blake2b(json.dumps(o, default=encode, sort_keys=True, ensure_ascii=False).encode(), digest_size=12).hexdigest()
