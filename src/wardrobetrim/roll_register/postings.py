from collections import Counter, defaultdict

from ..textscan import scan, tokens


class IndexChange:
    def __init__(self, removed, added, cards):
        self.removed = removed
        self.added = added
        self.cards = cards

    def summary(self):
        return dict(removed_terms=self.removed, added_terms=self.added, changed_entries=self.cards)


def weighted_words(card):
    clusters = (set(tokens(card['title'])), set(tokens(card['family'])), set(tokens(' '.join(card['aliases']))))
    postings = {token: min(freq, 4) for token, freq in Counter(p.term for p in scan(card['content'])).items()}
    for channel, frequency in zip(clusters, [4, 1, 3]):
        for name in channel:
            postings[name] = postings.get(name, 0) + frequency
    return postings


def revise(old, before, after, touched):
    postings = defaultdict(dict)
    for item_id, object_ in after.items():
        for word, weight in weighted_words(object_).items():
            postings[word][item_id] = weight
    previous = set(old)
    next_ = set(postings)
    return dict(postings), IndexChange(len(previous - next_), len(next_ - previous), len(touched))


def overlap(one, two):
    p, q = sorted((one, two), key=lambda card: card['starts'])
    return q['starts'] < p['ends']
