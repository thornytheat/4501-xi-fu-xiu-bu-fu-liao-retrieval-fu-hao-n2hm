from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class Candidate:
    key: str
    ranks: tuple[tuple[str, int], ...]
    lexical_matches: tuple[str, ...]
    strength: float
    card: dict


@dataclass(frozen=True, slots=True)
class Retrieval:
    ordered: tuple[Candidate, ...]
    lane_sizes: dict
    reason: str

    def stats(self):
        return {'reason': self.reason, 'returned': len(self.ordered), 'lanes': self.lane_sizes, 'agreement': agreement(self.ordered)}


def lane_order(strengths):
    items = [(key, score) for key, score in strengths.items() if isfinite(score) and score > 0]
    return [key for key, _ in sorted(items, key=lambda item: (-item[1], item[0]))]


def agreement(ordered):
    if not ordered:
        return {'multi_source': 0, 'exclusive': {}, 'largest_rank_gap': 0, 'rank_ceiling': {}}
    low, high = {}, {}
    unique = {}
    multiple = 0
    disparity = 0
    for candidate in ordered:
        ranks = dict(candidate.ranks)
        if len(ranks) > 1:
            multiple += 1
        if len(ranks) == 1:
            lane = next(iter(ranks))
            unique[lane] = unique.get(lane, 0) + 1
        if ranks:
            disparity = max(disparity, max(ranks.values()) - min(ranks.values()))
        for name, position in ranks.items():
            low[name] = min(position, low.get(name, position))
            high[name] = max(position, high.get(name, 0))
    envelopes = {name: [low[name], maximum] for name, maximum in high.items()}
    return {'multi_source': multiple, 'exclusive': unique, 'largest_rank_gap': disparity, 'rank_ceiling': envelopes}
