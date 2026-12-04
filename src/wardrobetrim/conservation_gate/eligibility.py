from collections import Counter
from dataclasses import asdict, dataclass

from .contracts import Restriction


@dataclass(frozen=True, slots=True)
class GateResult:
    valid: dict
    denied: dict
    review: dict

    def totals(self):
        failures = dict(Counter(self.denied.values()))
        return {'eligible': len(self.valid), 'considered': len(self.valid) + len(self.denied), 'control': self.review, 'blocked': failures}


def encode(key, row, previous):
    return asdict(Restriction.decode(key, row, previous))


def target_value(rule, document):
    if rule.axis == 'scope':
        return document['attrs'].get('scope')
    return document.get(rule.axis)


def applies(rule, actor):
    if rule.subject in ('*', actor.name):
        return True
    role, sep, name = rule.subject.partition(':')
    return sep == ':' and role == 'role' and name in actor.roles


def intersect(lower, upper, entry):
    return lower < entry.ends and upper > entry.starts


class AccessMatrix:
    order = ('key', 'scope', 'source', 'family', 'region')

    def __init__(self, entries, actor, now):
        self.as_of = now
        self.actor = actor
        self.slots = set()
        self.constraints = []
        for source in entries.values():
            rule = Restriction(**source)
            if not applies(rule, self.actor):
                continue
            if rule.action == 'block':
                self.constraints.append(rule)
            elif intersect(now, now + 1, rule):
                self.slots.add(rule.target)
        self.constraints.sort(key=lambda item: (self.order.index(item.axis), item.starts, item.key))

    def visible_now(self, document):
        if not set(document['roles']).intersection(self.actor.roles):
            return 'AUDIENCE'
        required = document['attrs'].get('scope')
        if required is not None and required not in self.slots:
            return 'SCOPE'
        return None

    def blocked(self, document, at, until):
        for flag in self.constraints:
            if target_value(flag, document) != flag.target:
                continue
            if intersect(at, until, flag) or intersect(self.as_of, self.as_of + 1, flag):
                return flag.reason
        return None

    def stamp(self, rows):
        when = self.as_of
        subjects = sorted(key for key, card in rows.items() if card['starts'] <= when < card['ends']
                          and self.visible_now(card) is None and self.blocked(card, when, when + 1) is None)
        return [self.actor.name, subjects, sorted(self.slots)]
