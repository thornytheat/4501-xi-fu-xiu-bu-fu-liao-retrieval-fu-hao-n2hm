from dataclasses import asdict, dataclass

from ..storage import Fault, integer, record, sequence, string
from ..textscan import normalize


@dataclass(frozen=True, slots=True)
class Card:
    key: str
    title: str
    content: str
    aliases: tuple[str, ...]
    region: str
    family: str
    source: str
    starts: int
    ends: int
    roles: tuple[str, ...]
    attrs: dict

    @classmethod
    def decode(cls, key, raw, fields):
        start = integer(raw.get('starts'), 'starts')
        end = integer(raw.get('ends'), 'ends')
        if start >= end:
            raise Fault('EMPTY_WINDOW', '目录条目须有独立的开始与结束时刻')
        aliases = sequence(raw.get('aliases', []), 'aliases', 26)
        roles = sequence(raw.get('roles', ['public']), 'roles', 12)
        if not roles:
            raise Fault('EMPTY_AUDIENCE', '条目须明确声明公开或允许的身份')
        return cls(key, string(raw.get('title'), 'title', 145),
                   string(raw.get('content'), 'content', 6400),
                   tuple(dict.fromkeys(string(alias, 'alias', 85) for alias in aliases)),
                   normalize(string(raw.get('region'), 'region', 65)),
                   normalize(string(raw.get('family'), 'family', 65)),
                   normalize(string(raw.get('source'), 'source', 65)), start, end,
                   tuple(sorted({normalize(string(role, 'role', 40)) for role in roles})),
                   RollSpecification.from_wire(raw.get('attrs'), fields).to_wire())

    def as_entry(self):
        result = asdict(self)
        result['aliases'] = list(result['aliases'])
        result['roles'] = list(result['roles'])
        return result


@dataclass(frozen=True, slots=True)
class RollSpecification:
    stock_cm: int
    sealed_cm: int
    dye_lot: str
    fiber: str
    stitches: tuple[str, ...]
    declared_delta: int
    needle_max: int
    width_mm: int

    @classmethod
    def from_wire(cls, row, spec):
        fields = record(row)
        unknown = fields.keys() - spec.keys()
        if unknown:
            raise Fault('UNKNOWN_ATTRIBUTE', '含有该业务登记册未声明的字段：' + ', '.join(sorted(unknown)))
        return cls(
            stock_cm=integer(fields.get('stock_cm'), 'stock_cm', spec['stock_cm']['min'], spec['stock_cm']['max']),
            sealed_cm=integer(fields.get('sealed_cm'), 'sealed_cm', spec['sealed_cm']['min'], spec['sealed_cm']['max']),
            dye_lot=normalize(string(fields.get('dye_lot'), 'dye_lot', 92)),
            fiber=normalize(string(fields.get('fiber'), 'fiber', 92)),
            stitches=normalized_set(fields.get('stitches'), 'stitches'),
            declared_delta=integer(fields.get('declared_delta'), 'declared_delta', spec['declared_delta']['min'], spec['declared_delta']['max']),
            needle_max=integer(fields.get('needle_max'), 'needle_max', spec['needle_max']['min'], spec['needle_max']['max']),
            width_mm=integer(fields.get('width_mm'), 'width_mm', spec['width_mm']['min'], spec['width_mm']['max']),
        )

    def to_wire(self):
        return {
            'stock_cm': self.stock_cm,
            'sealed_cm': self.sealed_cm,
            'dye_lot': self.dye_lot,
            'fiber': self.fiber,
            'stitches': list(self.stitches),
            'declared_delta': self.declared_delta,
            'needle_max': self.needle_max,
            'width_mm': self.width_mm,
        }


def normalized_set(values, label):
    allowed = {normalize(string(item, label, 85)) for item in sequence(values, label, 16)}
    return tuple(sorted(allowed))
