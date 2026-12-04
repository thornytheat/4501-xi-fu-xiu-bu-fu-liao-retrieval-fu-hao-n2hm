from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

CHANNELS = ('catalog', 'dictionary', 'policy', 'signals')


class Fault(ValueError):
    def __init__(self, reason, message, status=422):
        self.reason, self.status = reason, status
        ValueError.__init__(self, message)


def canonical(data):
    options = dict(ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))
    try:
        return json.JSONEncoder(**options).encode(data)
    except (ValueError, TypeError) as error:
        raise Fault('BAD_JSON', '结构化数据含不兼容字段') from error


def fingerprint(record):
    data = canonical(record).encode('utf-8')
    return sha256(data).hexdigest()


def integer(value, name, low=0, high=2**40):
    if type(value) is int and low <= value <= high:
        return value
    raise Fault('BAD_FIELD', f'{name} 超出业务整数值域')


def string(raw, name, size=120, empty=False):
    if not isinstance(raw, str):
        raise Fault('BAD_FIELD', f'{name} 须为文本')
    accepted = raw.strip()
    if len(raw) > size or not (accepted or empty):
        raise Fault('BAD_FIELD', f'{name} 长度不符合登记要求')
    return accepted


def record(submission):
    if not isinstance(submission, dict):
        raise Fault('BAD_RECORD', '输入必须使用对象结构')
    return submission


def sequence(elements, name, maximum=400):
    if not isinstance(elements, list) or len(elements) > maximum:
        raise Fault('BAD_FIELD', f'列表 {name} 超过登记上限')
    return elements


@dataclass(frozen=True, slots=True)
class Edition:
    channel: str
    revision: int
    effective: int
    digest: str
    data: dict

    def stamp(self):
        return {'effective': self.effective, 'digest': self.digest, 'revision': self.revision}


@dataclass(frozen=True)
class Projection:
    data: dict
    accepted: tuple
    rejected: tuple

    def line_items(self):
        return {'accepted': self.accepted, 'rejected': self.rejected}


def amend_rows(current, operation_set, decode, *, tombstones=frozenset(), remove=True):
    result = dict(current)
    used, bad = {}, []
    operations = sequence(operation_set, 'operations')
    for line, value in enumerate(operations, start=1):
        identifier = None
        try:
            fields = record(value)
            identifier = string(fields.get('key'), 'key', 72)
            if identifier in used:
                raise Fault('DUPLICATE_KEY', '该标识已记入本次操作')
            match (fields.get('op', 'upsert'), remove):
                case ('retire', True):
                    if identifier not in result:
                        raise Fault('MISSING_KEY', '未找到需撤下的明细')
                    result.pop(identifier)
                case ('upsert', _):
                    if identifier in tombstones:
                        raise Fault('RETIRED_KEY', '已撤销标识需重新签发')
                    result[identifier] = decode(identifier, fields, result.get(identifier))
                case _:
                    raise Fault('BAD_OPERATION', '此操作不能应用于当前登记册')
        except Fault as conflict:
            bad.append({'line': line, 'key': identifier, 'reason': conflict.reason, 'message': str(conflict)})
        else:
            used[identifier] = True
    return result, tuple(used), tuple(bad)


DDL = '''
CREATE TABLE IF NOT EXISTS states (
    group_name TEXT, epoch INTEGER, instant INTEGER, signature TEXT,
    event_kind TEXT, source_epoch INTEGER, delta TEXT,
    PRIMARY KEY (group_name,epoch),
    UNIQUE (group_name,instant)
);
CREATE TABLE IF NOT EXISTS sheets (id TEXT PRIMARY KEY, json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS actions (id TEXT PRIMARY KEY, json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS handled (id TEXT PRIMARY KEY, json TEXT NOT NULL);
'''


class Database:
    def __init__(self, filename):
        self.location = str(filename)
        Path(filename).parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as repo:
            repo.read('PRAGMA journal_mode=WAL')
            repo.session.executescript(DDL)

    @contextmanager
    def transaction(self, *, write=False, read=False):
        session = sqlite3.connect(self.location, timeout=5, isolation_level=None)
        session.row_factory = sqlite3.Row
        try:
            if write or read:
                session.execute('BEGIN ' + ('IMMEDIATE' if write else 'DEFERRED'))
            yield Ledger(session)
        except BaseException:
            session.rollback()
            raise
        else:
            session.commit()
        finally:
            session.close()


def delta(current, old):
    patch = {key: value for key, value in current.items() if old.get(key) != value}
    dropped = [key for key in old if key not in current]
    return dict(replace=patch, drop=dropped)


class Ledger:
    def __init__(self, conn):
        self.session = conn

    def read(self, command, *values):
        return self.session.execute(command, values)

    def edition(self, channel, *, at=None, revision=None):
        sql = 'SELECT * FROM states WHERE group_name=? AND (? IS NULL OR instant<=?) AND (? IS NULL OR epoch<=?) ORDER BY epoch'
        entries = list(self.read(sql, channel, at, at, revision, revision))
        if not entries or (revision is not None and entries[-1]['epoch'] != revision):
            return None
        body = {}
        for state in entries:
            change = json.loads(state['delta'])
            body.update(change['replace'])
            for ref in change['drop']:
                body.pop(ref, None)
        current = entries[-1]
        return Edition(channel, current['epoch'], current['instant'], current['signature'], body)

    def require_base(self, channel, expected):
        active = self.edition(channel)
        version = 0 if active is None else active.revision
        if version == expected:
            return active
        raise Fault('REVISION_CONFLICT', f'登记册已有世代 {version}', 409)

    def append(self, channel, expected, effective, data, origin, *, parent=None):
        former = self.require_base(channel, expected)
        if former is not None and effective <= former.effective:
            raise Fault('EFFECTIVE_ORDER', '新事件不得覆盖较晚的生效时点', 409)
        digest = fingerprint(data)
        payload = delta(data, former.data if former else {})
        self.read('INSERT INTO states VALUES(?,?,?,?,?,?,?)', channel, expected + 1, effective, digest, origin,
                  parent or expected or None, canonical(payload))
        return Edition(channel, expected + 1, effective, digest, data)

    def chronology(self, channel, limit=20):
        statement = ('SELECT epoch revision,instant effective,signature digest,event_kind origin,source_epoch parent_revision '
                     'FROM states WHERE group_name=? ORDER BY epoch DESC LIMIT ?')
        return [dict(item) for item in self.read(statement, channel, limit)]

    def document(self, namespace, identifier):
        if namespace not in ('sheets', 'actions', 'handled'):
            raise RuntimeError('unknown ledger table')
        row = self.read(f'SELECT json FROM {namespace} WHERE id=?', identifier).fetchone()
        return json.loads(row[0]) if row else None

    def draft(self, ticket):
        return self.document('sheets', ticket)

    def put_draft(self, ticket, channel, base, digest, projection):
        draft = dict(channel=channel, base_revision=base, requested=digest,
                     candidate=canonical(projection.data), line_items=canonical(projection.line_items()),
                     state='staged', release_revision=None)
        self.read('INSERT INTO sheets VALUES(?,?)', ticket, canonical(draft))

    def transition(self, ticket, state, revision=None):
        ticket_data = self.draft(ticket)
        if ticket_data and ticket_data['state'] == 'staged':
            ticket_data.update(state=state, release_revision=revision)
            self.read('UPDATE sheets SET json=? WHERE id=?', canonical(ticket_data), ticket)

    def replay(self, ticket, requested):
        action = self.document('actions', ticket)
        if not action:
            return None
        if action['input'] != requested:
            raise Fault('TICKET_CONFLICT', '操作编号与历史记录冲突', 409)
        return action['output']

    def operation(self, ticket, requested, result):
        self.read('INSERT INTO actions VALUES(?,?)', ticket, canonical(dict(input=requested, output=result)))

    def receipt(self, identifier):
        return self.document('handled', identifier)

    def put_receipt(self, identifier, audience, request, live, body, clock, *, plan=None, window=None, request_body=None):
        packed = dict(audience=audience, requested=request, live_fingerprint=live, body=canonical(body), issued=clock,
                      plan=plan, window=window, request_body=canonical(request_body) if request_body is not None else None)
        self.read('INSERT INTO handled VALUES(?,?)', identifier, canonical(packed))
