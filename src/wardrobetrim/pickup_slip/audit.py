from collections import Counter
from hashlib import blake2s
import json
from dataclasses import dataclass
from ..storage import Fault, canonical, fingerprint


def owner_hash(reader):
    actor = canonical({'principal': reader.name, 'permissions': tuple(reader.roles)})
    return blake2s(actor.encode()).hexdigest()


@dataclass(frozen=True)
class Validated:
    reader: object
    binding: object

    def receipt(self, database, key):
        current = database.receipt(key)
        private = current is None or current['audience'] != owner_hash(self.reader)
        if private:
            raise Fault('RECEIPT_MISSING', '访问凭据对当前回执无效', 404)
        related = current['live_fingerprint'] == self.binding.digest()
        if not related:
            raise Fault('RECEIPT_EXPIRED', '生效版次已变更，原回执不允许作为当前证据', 409)
        return current


def load(database, key, reader, live):
    inspection = Validated(reader, live)
    return inspection.receipt(database, key)


def previous(database, key, actor, clock):
    if not key:
        return (None, 'none')
    inspection = Validated(actor, clock)
    try:
        data = inspection.receipt(database, key)
    except Fault as exc:
        return (None, 'unavailable' if exc.status == 404 else 'expired')
    public = json.loads(data['body'])
    return (dict(query=public['query'], context=public.get('context', {})), 'current')


def retry(db, identifier, raw, reader, binding):
    stored = db.receipt(identifier)
    if stored is None:
        return None
    record = Validated(reader, binding).receipt(db, identifier)
    digest = fingerprint(raw)
    if record['requested'] == digest:
        return json.loads(record['body'])
    raise Fault('REQUEST_ID_CONFLICT', '一次查找标记只可提交一种请求', 409)


def versions(editions, stamp):
    payload = stamp.summary()
    ruler = []
    for stream, source in editions.items():
        revision = source.revision
        observed = payload[stream]['revision']
        origin = source.digest
        ruler.append(dict(register=stream, used_revision=revision, observed_revision=observed, as_of_revision=revision!=observed,
                          content_digest=origin))
    return ruler
