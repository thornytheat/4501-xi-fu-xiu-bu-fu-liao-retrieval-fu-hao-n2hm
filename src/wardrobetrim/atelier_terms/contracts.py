from dataclasses import dataclass
from types import MappingProxyType

from ..storage import Fault, integer, record, sequence, string
from ..textscan import normalize


@dataclass(frozen=True, slots=True)
class Gloss:
    key: str
    trigger: str
    replacement: str
    mode: str
    priority: int
    catchment: str
    intent: str
    starts: int
    ends: int

    @classmethod
    def decode(cls, key, source, previous):
        phrase = normalize(string(source.get('from'), 'from', 85))
        replacement = normalize(string(source.get('to'), 'to', 85))
        mode = source.get('mode', 'replace')
        if phrase == replacement or mode not in ('replace', 'expand'):
            raise Fault('BAD_ALIAS', '替代短语必须不同，且方式为 replace 或 expand')
        starts = integer(source.get('starts', 0), 'starts')
        ends = integer(source.get('ends', 2**40), 'ends')
        if starts >= ends:
            raise Fault('EMPTY_WINDOW', '词条启用和停用时刻必须有间隔')
        return cls(key, phrase, replacement, mode, integer(source.get('priority', 0), 'priority', -200, 200),
                   normalize(string(source.get('region', ''), 'region', empty=True)),
                   normalize(string(source.get('intent', ''), 'intent', empty=True)), starts, ends)


@dataclass(frozen=True, slots=True)
class Demand:
    text: str
    rewritten: str
    terms: tuple[str, ...]
    changes: tuple[dict, ...]
    region: str
    intent: str
    at: int
    start: int
    stop: int
    limit: int
    facets: MappingProxyType
    context_status: str

    def summary(self):
        return {'normalized': self.rewritten, 'terms': list(self.terms), 'changes': list(self.changes),
                'region': self.region, 'intent': self.intent, 'at': self.at, 'context': self.context_status}


def parse_window(payload, at, intent):
    start = integer(payload.get('start', at), 'start')
    stop = integer(payload.get('stop', start + 3600), 'stop')
    if start >= stop:
        raise Fault('EMPTY_WINDOW', f'{intent or "本次请求"}的开始时刻须早于结束')
    return start, stop


@dataclass(frozen=True, slots=True)
class WorkshopFilters:
    length_cm: int | None = None
    stitch: str | None = None
    max_delta: int | None = None
    material: str | None = None
    cuts: int | None = None
    lengths_cm: tuple[int, ...] | None = None
    single_roll: int | None = None
    needle_grade: int | None = None
    min_width_mm: int | None = None

    def constraints(self):
        selected = {}
        if self.length_cm is not None:
            selected['length_cm'] = self.length_cm
        if self.stitch is not None:
            selected['stitch'] = self.stitch
        if self.max_delta is not None:
            selected['max_delta'] = self.max_delta
        if self.material is not None:
            selected['material'] = self.material
        if self.cuts is not None:
            selected['cuts'] = self.cuts
        if self.lengths_cm is not None:
            selected['lengths_cm'] = self.lengths_cm
        if self.single_roll is not None:
            selected['single_roll'] = self.single_roll
        if self.needle_grade is not None:
            selected['needle_grade'] = self.needle_grade
        if self.min_width_mm is not None:
            selected['min_width_mm'] = self.min_width_mm
        return selected


def interpret_filters(value, blueprint):
    submitted = record(value)
    extras = set(submitted).difference(('length_cm', 'stitch', 'max_delta', 'material', 'cuts', 'lengths_cm', 'single_roll', 'needle_grade', 'min_width_mm',))
    if extras:
        raise Fault('UNKNOWN_FILTER', '未登记的筛选项：' + '、'.join(sorted(extras)))
    filters = {}
    for name, entry in blueprint.items():
        if name not in submitted:
            continue
        value = submitted[name]
        if entry['type'] == 'number':
            filters[name] = integer(value, name, entry.get('min', 0), entry.get('max', 10**7))
        elif entry['type'] == 'list':
            items = sequence(value, name, entry.get('size', 120))
            chosen = tuple(integer(item, name, entry.get('min', 0), entry.get('max', 10**7)) for item in items)
            if not chosen:
                raise Fault('BAD_FIELD', f'{name} 至少列出一段原长')
            filters[name] = chosen
        elif entry['type'] == 'set':
            filters[name] = tuple(dict.fromkeys(normalize(string(item, name)) for item in sequence(value, name, 12)))
        else:
            filters[name] = normalize(string(value, name))
    return WorkshopFilters(**filters).constraints()
