from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Offer:
    candidate: object
    value: float
    reason: str
    detail: dict

    def summary(self):
        return {'key': self.candidate.key, 'title': self.candidate.card['title'],
                'value': round(self.value, 8), 'reason': self.reason, 'detail': self.detail,
                'sources': dict(self.candidate.ranks), 'matched': list(self.candidate.lexical_matches)}


@dataclass(frozen=True, slots=True)
class Decision:
    offers: tuple[Offer, ...]
    excluded: dict
    reason: str

    def summary(self):
        return {'reason': self.reason, 'omitted': self.excluded}
