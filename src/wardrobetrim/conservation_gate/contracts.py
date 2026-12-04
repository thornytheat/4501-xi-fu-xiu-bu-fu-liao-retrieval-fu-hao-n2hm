from dataclasses import dataclass

from ..storage import Fault, integer, sequence, string
from ..textscan import normalize


@dataclass(frozen=True, slots=True)
class Reader:
    name: str = 'anonymous'
    roles: tuple[str, ...] = ('public',)

    @classmethod
    def decode(cls, source):
        name = normalize(string(source.get('name'), 'name', 80))
        roles = tuple(sorted({normalize(string(role, 'role', 40)) for role in sequence(source.get('roles'), 'roles', 16)} | {'public'}))
        return cls(name, roles)


@dataclass(frozen=True, slots=True)
class Restriction:
    key: str
    action: str
    axis: str
    target: str
    subject: str
    reason: str
    starts: int
    ends: int

    @classmethod
    def decode(cls, key, raw, previous):
        action = raw.get('action')
        axis = raw.get('axis')
        if (action == 'grant' and axis != 'scope') or (action == 'block' and axis not in ('key', 'region', 'family', 'source', 'scope')):
            raise Fault('BAD_RULE', '授权只支持业务范围，禁用需要有效选择字段')
        if action not in ('block', 'grant'):
            raise Fault('BAD_RULE', '支持 block 和 grant 操作')
        start = integer(raw.get('starts'), 'starts')
        end = integer(raw.get('ends'), 'ends')
        if start >= end:
            raise Fault('EMPTY_WINDOW', '管制时窗须为半开区间')
        target = string(raw.get('target'), 'target', 80)
        subject = normalize(string(raw.get('subject', '*'), 'subject', 80))
        if action == 'grant' and subject == '*':
            raise Fault('UNBOUND_GRANT', '业务范围授权须填写具体身份')
        return cls(key, action, axis, target if axis == 'key' else normalize(target), subject,
                   string(raw.get('reason'), 'reason', 70), start, end)
