from dataclasses import replace
import unittest

from wardrobetrim.settings import configuration, default_sample, read
from wardrobetrim.conservation_gate.contracts import Reader
from wardrobetrim.conservation_gate.service import amendments as policy_amendments, restrict
from wardrobetrim.roll_register.service import amendments
from wardrobetrim.allotment.service import decide
from wardrobetrim.atelier_terms.service import amendments as dictionary_amendments, prepare
from wardrobetrim.weave_lookup.contracts import Retrieval
from wardrobetrim.weave_lookup.service import shortlist
from wardrobetrim.dye_observations.service import amendments as signal_amendments, derive


class TestOperatingOutcome(unittest.TestCase):
    def setUp(self):
        data = read(default_sample())
        self.settings = configuration()
        self.actor = Reader.decode(data['reader'])
        self.demand = prepare(data['query'], clock=data['query']['at'], dictionary=dictionary_amendments({}, data['dictionary']).data, settings=self.settings)
        index = amendments({}, data['catalog'], self.settings).data
        policy = policy_amendments({}, data['policy']).data
        valid = restrict(index['rows'], policy, self.demand, self.actor, self.demand.at).valid
        self.candidates = shortlist(index, valid, self.demand, self.settings)
        signals = signal_amendments({}, data['signals'], self.settings).data
        self.measures = derive(self.candidates.ordered, signals, self.demand, self.settings)

    def options(self, view=None, demand=None):
        return decide(view or self.candidates, demand or self.demand, self.measures, self.settings, self.actor)

    def test_all_offers_include_operational_controls(self):
        decision = self.options()
        self.assertTrue(decision.offers)
        self.assertTrue(all(option.detail['controls'] for option in decision.offers))

    def test_maximum_results_is_enforced(self):
        outcome = self.options(demand=replace(self.demand, limit=1))
        self.assertEqual(len(outcome.offers), 1)
        self.assertEqual(outcome.offers[0].detail['placement']['original_position'], 1)

    def test_no_candidates_leaves_no_release_or_score(self):
        outcome = self.options(view=Retrieval((), {}, 'NO_ELIGIBLE_ENTRY'))
        self.assertEqual(outcome.offers, ())
        self.assertEqual(outcome.reason, 'NO_ELIGIBLE_ENTRY')

    def test_reordered_input_keeps_business_winner(self):
        changed = replace(self.candidates, ordered=tuple(reversed(self.candidates.ordered)))
        before = self.options()
        after = self.options(changed)
        self.assertEqual(before.offers[0].candidate.key, after.offers[0].candidate.key)

    def test_first_offer_contains_domain_constraint(self):
        answer = self.options().offers[0].detail
        self.assertIn('issue_cm', answer['placement'])
        self.assertIsNotNone(answer['placement']['issue_cm'])
