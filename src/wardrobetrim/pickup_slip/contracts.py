from dataclasses import dataclass, fields
from uuid import uuid4
from .audit import owner_hash
from ..storage import fingerprint, string


@dataclass(frozen=True, slots=True)
class Binding:
    catalog: dict
    dictionary: dict
    policy: dict
    signals: dict
    window: str = ''

    @classmethod
    def for_editions(cls, editions, *, window=''):
        basis = {entry.name: editions[entry.name].stamp() for entry in fields(cls) if entry.name != 'window'}
        return cls(window=window, **basis)

    def summary(self):
        return vars_for_record(self)

    def digest(self):
        return fingerprint(self.summary())


def vars_for_record(binding):
    distribution = {}
    for form in fields(binding):
        values = getattr(binding, form.name)
        distribution[form.name] = values.copy() if isinstance(values, dict) else values
    return distribution


def request_key(original):
    if 'id' in original:
        return string(original['id'], 'id', size=90)
    return f'{uuid4()}'


def audience(reader):
    return owner_hash(reader)
