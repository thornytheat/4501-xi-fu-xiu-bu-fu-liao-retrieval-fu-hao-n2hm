from collections import defaultdict
from math import sqrt

from ..textscan import tokens
from .contracts import lane_order


def matched_ratio(have, need):
    denominator = len(set(need))
    if denominator == 0:
        return 0.0
    return len(set(have) & set(need)) / denominator


def lexical(terms, index, accessible):
    matches = defaultdict(dict)
    for token in terms:
        for identifier, tf in index.get(token, {}).items():
            if identifier in accessible:
                matches[identifier][token] = tf
    scores = {}
    for identifier, view in matches.items():
        card = accessible[identifier]
        title_terms = set(tokens(card['title']))
        common = set(view).intersection(title_terms)
        body_penalty = sqrt(max(1, len(tokens(card['content']))))
        title_score = (2 * len(common)) / max(1, len(terms) + len(title_terms))
        word_score = sum(min(tf, 10) for tf in view.values()) / (max(1, len(terms)) * body_penalty)
        scores[identifier] = title_score + 0.55 * word_score
    return scores, {key: tuple(accepted) for key, accepted in matches.items()}


def fuse(lanes, *, constant, channel_weight):
    assignments = defaultdict(dict)
    for group, strength in lanes.items():
        if channel_weight[group] > 0:
            for position, candidate in enumerate(lane_order(strength), 1):
                assignments[candidate][group] = position
    potential = []
    for candidate, routes in assignments.items():
        votes = [channel_weight[zone] / sqrt(slot) for zone, slot in routes.items()]
        strongest = max(votes)
        supplemental = sum(votes) - strongest
        strength = (strongest + 0.50 * supplemental + 0.05 * (len(votes) - 1)) / constant
        potential.append((candidate, strength, tuple(routes.items())))
    potential.sort(key=lambda entry: (-entry[1], entry[0]))
    return potential


def reached_by(listing):
    return {name: len(list(values)) for name, values in listing.items()}
