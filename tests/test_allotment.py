from dataclasses import replace
import unittest

from wardrobetrim.allotment.selection import pick_bundle
from wardrobetrim.settings import configuration, default_sample, read
from wardrobetrim.conservation_gate.contracts import Reader
from wardrobetrim.conservation_gate.service import amendments as policy_amendments, restrict
from wardrobetrim.roll_register.service import amendments
from wardrobetrim.allotment.service import decide
from wardrobetrim.allotment.contracts import Offer
from wardrobetrim.atelier_terms.service import amendments as dictionary_amendments, prepare
from wardrobetrim.weave_lookup.contracts import Candidate, Retrieval
from wardrobetrim.weave_lookup.service import shortlist
from wardrobetrim.dye_observations.service import amendments as signal_amendments, derive


def fake(key, title, stock, sealed, lot, colour, strength=0.1):
    card = {'key': key, 'title': title, 'attrs': {'stock_cm': stock, 'sealed_cm': sealed, 'dye_lot': lot}}
    candidate = Candidate(key, (), (), strength, card)
    return Offer(candidate, strength, 'DYE_AND_STITCH', {
        'dye_lot': lot, 'issue_cm': 1, 'remaining_cm': stock - sealed, 'colour': {'value': colour},
    })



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


class TestBundlePlanning(unittest.TestCase):
    def test_each_piece_is_cut_at_its_own_length(self):
        plan = pick_bundle([fake('A', '甲', 400, 10, 'lot-a', 30)], (40, 70))
        self.assertIsNotNone(plan)
        self.assertEqual(plan[0]['pieces'], [40, 70])
        self.assertEqual(plan[0]['cuts'], 2)
        self.assertEqual(plan[0]['issue_cm'], 110)

    def test_offcuts_cannot_be_spliced_into_one_piece(self):
        # Two remnants that only reach the length when added together.
        rolls = [fake('A', '甲', 100, 10, 'lot-a', 30), fake('B', '乙', 100, 10, 'lot-a', 30)]
        self.assertIsNone(pick_bundle(rolls, (120,)))

    def test_total_over_capacity_rejects_the_whole_plan(self):
        rolls = [fake('A', '甲', 100, 10, 'lot-a', 30)]
        self.assertIsNone(pick_bundle(rolls, (60, 60)))

    def test_remnant_roll_is_finished_before_a_fresh_roll(self):
        # Both lots can hold the order; cutting all pieces from the smaller
        # remnant keeps the patches identical and does not open a new roll.
        rolls = [fake('FRESH', '新卷', 600, 10, 'lot-a', 20),
                 fake('REMNANT', '残卷', 200, 10, 'lot-a', 25)]
        plan = pick_bundle(rolls, (60, 60, 60))
        self.assertEqual([entry['stock'] for entry in plan], ['REMNANT'])

    def test_one_whole_roll_wins_when_patches_should_match(self):
        # Two rolls in one lot: cutting every piece from one roll keeps the
        # patches identical even though a remnant is left behind.
        rolls = [fake('EVEN', '整卷', 700, 10, 'lot-a', 20),
                 fake('ODD', '残卷', 400, 10, 'lot-a', 60)]
        plan = pick_bundle(rolls, (150, 150, 150, 150), lot_limit=60)
        self.assertEqual([entry['stock'] for entry in plan], ['EVEN'])

    def test_roll_over_capacity_is_dropped_not_trimmed(self):
        rolls = [fake('A', '甲', 200, 10, 'lot-a', 20), fake('B', '乙', 200, 10, 'lot-a', 20)]
        plan = pick_bundle(rolls, (50, 50, 50), lot_limit=60)
        self.assertIsNotNone(plan)
        for entry in plan:
            self.assertLessEqual(entry['issue_cm'], 190)
        self.assertEqual(sum(entry['issue_cm'] for entry in plan), 150)

    def test_mixed_lengths_never_combine_into_a_single_piece(self):
        rolls = [fake('A', '甲', 300, 10, 'lot-a', 20)]
        plan = pick_bundle(rolls, (30, 90, 150))
        self.assertIsNotNone(plan)
        self.assertEqual(sorted(plan[0]['pieces']), [30, 90, 150])
