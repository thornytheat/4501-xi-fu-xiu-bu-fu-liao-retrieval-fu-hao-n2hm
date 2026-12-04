from hashlib import blake2s, sha256
import json
from dataclasses import dataclass
from ..storage import Fault, canonical, fingerprint


def owner_hash(reader):
    actor = canonical({'principal': reader.name, 'permissions': tuple(reader.roles)})
    return blake2s(actor.encode()).hexdigest()


def plan_digest(body_or_plan):
    if isinstance(body_or_plan, dict) and 'pickup' in body_or_plan:
        plan = (body_or_plan.get('pickup') or {}).get('cut_plan')
    else:
        plan = body_or_plan
    return fingerprint(plan) if plan else ''


def window_digest(binding):
    return fingerprint(binding.window)


def outcome_marker(ticket):
    values = (ticket['trim_lots'], ticket.get('answer'), ticket['live_binding'], ticket['query'], ticket['decision'])
    framed = canonical(values).encode()
    return sha256(b'\x01' + framed).hexdigest()


def verify_content(content):
    stamped = content.get('trace') or {}
    if stamped.get('result_digest') != outcome_marker(content):
        raise Fault('RECEIPT_MISMATCH', '这张回执的裁决摘要与已存数据不符', 409)
    return content


def audience(stored, reader):
    if stored is None or stored['audience'] != owner_hash(reader):
        raise Fault('RECEIPT_MISSING', '访问凭据对当前回执无效', 404)


@dataclass(frozen=True)
class Validated:
    reader: object
    binding: object

    def receipt(self, database, key):
        stored = database.receipt(key)
        audience(stored, self.reader)
        if stored['live_fingerprint'] != self.binding.digest():
            raise Fault('RECEIPT_EXPIRED', '生效版次已变更，原回执不允许作为当前证据', 409)
        return stored


def request_body_of(stored):
    raw = stored.get('request_body')
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
    return raw


def same_bundle(stored, binding, recompute):
    """A slip survives register moves until the preferred bundle changes."""
    plan = stored.get('plan')
    if not plan:
        return False
    if stored.get('window') != window_digest(binding):
        return False
    if recompute is None:
        return False
    payload = request_body_of(stored)
    if payload is None:
        return False
    return plan_digest(recompute(payload)) == plan


def readback(database, key, reader, binding, recompute=None):
    stored = database.receipt(key)
    audience(stored, reader)
    live = stored['live_fingerprint'] == binding.digest()
    if not live and not same_bundle(stored, binding, recompute):
        raise Fault('RECEIPT_EXPIRED', '首选拼配已变更，原取料签不再有效', 409)
    content = json.loads(stored['body'])
    return verify_content(content)


def load(database, key, reader, live, recompute=None):
    stored = database.receipt(key)
    audience(stored, reader)
    if stored['live_fingerprint'] != live.digest() and not same_bundle(stored, live, recompute):
        raise Fault('RECEIPT_EXPIRED', '首选拼配已变更，原取料签不再有效', 409)
    return stored


def previous(database, key, actor, clock):
    if not key:
        return (None, 'none')
    stored = database.receipt(key)
    try:
        audience(stored, actor)
        if stored['live_fingerprint'] != clock.digest():
            raise Fault('RECEIPT_EXPIRED', '生效版次已变更', 409)
    except Fault as exc:
        return (None, 'unavailable' if exc.status == 404 else 'expired')
    public = json.loads(stored['body'])
    return (dict(query=public['query'], context=public.get('context', {})), 'current')


def retry(db, identifier, raw, reader, binding, recompute=None):
    stored = db.receipt(identifier)
    if stored is None:
        return None
    audience(stored, reader)
    digest = fingerprint(raw)
    if stored['requested'] != digest:
        raise Fault('REQUEST_ID_CONFLICT', '一次查找标记只可提交一种请求', 409)
    if stored['live_fingerprint'] != binding.digest():
        if not same_bundle(stored, binding, recompute):
            raise Fault('RECEIPT_EXPIRED', '首选拼配已变更，请使用新取料签', 409)
    return json.loads(stored['body'])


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
