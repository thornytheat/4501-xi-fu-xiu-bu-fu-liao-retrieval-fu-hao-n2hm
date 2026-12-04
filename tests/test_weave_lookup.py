from dataclasses import replace
from types import MappingProxyType
import unittest

from wardrobetrim.settings import configuration, default_sample, read
from wardrobetrim.roll_register.service import amendments
from wardrobetrim.atelier_terms.service import prepare
from wardrobetrim.weave_lookup.matching import fuse, lexical
from wardrobetrim.weave_lookup.service import shortlist


class TestCandidateDiscovery(unittest.TestCase):
    def setUp(self):
        fixture = read(default_sample())
        self.config = configuration()
        records = amendments({}, fixture['catalog'], self.config).data
        self.index = records
        self.visible = records['rows']
        self.query = prepare(fixture['query'], clock=fixture['query']['at'], dictionary={}, settings=self.config)

    def test_empty_acl_mask_produces_no_rank_scores(self):
        # TRAP-35
        view = shortlist(self.index, {}, self.query, self.config)
        self.assertEqual(view.ordered, ())
        self.assertEqual(view.reason, 'NO_ELIGIBLE_ENTRY')
        self.assertEqual(view.stats()['agreement']['multi_source'], 0)

    def test_no_relevant_token_yields_empty_lexical_index(self):
        # TRAP-43
        results, words = lexical(('unlisted-8873',), self.index['postings'], self.visible)
        self.assertEqual((results, words), ({}, {}))

    def test_lane_scale_invariant_and_derived_from_ranks(self):
        # TRAP-50
        lanes = {'words': {'a': 20.0, 'b': 9.0}, 'semantic': {'b': .90, 'a':.17}}
        weights = {'words':1., 'semantic':.65}
        baseline = fuse(lanes, constant=12, channel_weight=weights)
        lanes['semantic'] = {k:v*10**6 for k,v in lanes['semantic'].items()}
        self.assertEqual(fuse(lanes, constant=12, channel_weight=weights), baseline)
        self.assertEqual([row[0] for row in baseline], ['a','b'])

    def test_mixed_query_sequence_does_not_poison_the_recall(self):
        # TRAP-53
        before = shortlist(self.index, self.visible, self.query, self.config)
        other = replace(self.query, terms=('unlisted-8873', 'nohit'), facets=MappingProxyType({}))
        shortlist(self.index, self.visible, other, self.config)
        self.assertEqual(shortlist(self.index, self.visible, self.query, self.config), before)

    def test_restricted_title_never_changes_authorized_lexical_weight(self):
        identifier = next(iter(self.visible))
        first = self.visible[identifier]
        allowed = {identifier:first}
        words = tuple(self.index['postings'])[:30]
        current = lexical(words, self.index['postings'], allowed)
        observed = {term:{key: value for key, value in entries.items() if key == identifier}
                    for term, entries in self.index['postings'].items()}
        self.assertEqual(lexical(words, observed, allowed), current)
