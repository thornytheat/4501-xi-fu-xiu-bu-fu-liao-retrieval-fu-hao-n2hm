import json

from .storage import CHANNELS, Fault, fingerprint, integer, record, string
from .conservation_gate.service import amendments as restrain
from .roll_register.service import amendments as reindex, restored
from .atelier_terms.service import amendments as rename
from .dye_observations.service import amendments as observe


class Operations:
    def __init__(self, settings):
        self.settings = settings

    def project(self, group, baseline, rows):
        match group:
            case 'catalog':
                return reindex(baseline, rows, self.settings)
            case 'dictionary':
                return rename(baseline, rows)
            case 'policy':
                return restrain(baseline, rows)
            case 'signals':
                return observe(baseline, rows, self.settings)
        raise Fault('UNKNOWN_CHANNEL', '登记册名称不存在')

    def seed(self, repo, payload):
        from_ = integer(payload.get('effective'), 'effective')
        existing = [repo.edition(kind) for kind in CHANNELS]
        if all(existing):
            return {version.channel: version.stamp() for version in existing}
        if any(existing):
            raise Fault('PARTIAL_SEED', '初始数据必须同时登记所有业务册', 409)
        candidate = {kind: self.project(kind, {}, payload[kind]) for kind in CHANNELS}
        bad = {name: data.line_items()['rejected'] for name, data in candidate.items() if data.rejected}
        if bad:
            raise Fault('INVALID_REGISTER', f'启动数据包含拒绝项 {bad}')
        return {name: repo.append(name, 0, from_, edition.data, 'initial').stamp() for name, edition in candidate.items()}

    def apply(self, repo, action, payload):
        values = record(payload)
        identifier = string(values.get('ticket'), 'ticket', 90)
        dispatch = {'stage': self.draft, 'cancel': self.withdraw, 'publish': self.promote, 'rollback': self.restore}
        if action not in dispatch:
            raise Fault('UNKNOWN_ACTION', '无效登记动作', 404)
        return dispatch[action](repo, identifier, values)

    @staticmethod
    def draft_response(identifier, saved):
        summary = json.loads(saved['line_items'])
        details = {'ticket': identifier, 'state': saved['state'], 'channel': saved['channel'], **summary}
        if saved['channel'] == 'catalog':
            details['index_delta'] = json.loads(saved['candidate'])['index_delta']
        return details

    def draft(self, repo, identifier, payload):
        changelist = payload.get('operations')
        group = string(payload.get('channel'), 'channel')
        if group not in CHANNELS:
            raise Fault('UNKNOWN_CHANNEL', '找不到登记册')
        base = integer(payload.get('base'), 'base', 1)
        mark = fingerprint(payload)
        current = repo.draft(identifier)
        if current:
            if current['requested'] == mark:
                return self.draft_response(identifier, current)
            raise Fault('TICKET_CONFLICT', '修改单号正处理其他内容', 409)
        repo.replay('rollback/' + identifier, mark)
        anchor = repo.require_base(group, base)
        fixed = self.project(group, anchor.data, changelist)
        repo.put_draft(identifier, group, base, mark, fixed)
        return self.draft_response(identifier, repo.draft(identifier))

    @staticmethod
    def existing(repo, identifier):
        prior = repo.draft(identifier)
        if prior is None:
            raise Fault('UNKNOWN_DRAFT', '找不到指定的审查单', 404)
        return prior

    def withdraw(self, repo, identifier, _payload):
        old = self.existing(repo, identifier)
        if old['release_revision'] is not None:
            raise Fault('ALREADY_PUBLISHED', '生效后须发补偿单', 409)
        repo.transition(identifier, 'cancelled')
        return dict(ticket=identifier, state='cancelled')

    def promote(self, repo, identifier, values):
        from_ = integer(values.get('effective'), 'effective')
        draft = self.existing(repo, identifier)
        report = json.loads(draft['line_items'])
        group = draft['channel']
        match draft['state']:
            case 'released':
                snapshot = repo.edition(group, revision=draft['release_revision'])
                if snapshot.effective != from_:
                    raise Fault('TICKET_CONFLICT', '不能重复指定生效时刻', 409)
            case 'staged' if report['accepted']:
                fixed = json.loads(draft['candidate'])
                snapshot = repo.append(group, draft['base_revision'], from_, fixed, identifier)
                repo.transition(identifier, 'released', snapshot.revision)
            case _:
                raise Fault('DRAFT_NOT_PUBLISHABLE', '未发现可公布的有效明细', 409)
        return dict(ticket=identifier, channel=group, state='released', edition=snapshot.stamp(), **report)

    def restore(self, repo, identifier, request):
        key, stamp = 'rollback/' + identifier, fingerprint(request)
        if existing := repo.replay(key, stamp):
            return existing
        if repo.draft(identifier):
            raise Fault('TICKET_CONFLICT', '草稿单号不能用于补偿', 409)
        last = integer(request.get('base'), 'base', 2)
        back = integer(request.get('target'), 'target', 1)
        current = repo.require_base('catalog', last)
        if back >= last:
            raise Fault('BAD_ROLLBACK', '补偿须指向已被替换的世代')
        origin = repo.edition('catalog', revision=back)
        if origin is None:
            raise Fault('UNKNOWN_REVISION', '补偿来源不存在', 404)
        adjusted = restored(origin.data, current.data)
        result = repo.append('catalog', last, integer(request.get('effective'), 'effective'), adjusted, key, parent=back)
        response = dict(ticket=identifier, channel='catalog', state='released', edition=result.stamp(),
                        restored_from=back, index_delta=adjusted['index_delta'])
        repo.operation(key, stamp, response)
        return response
