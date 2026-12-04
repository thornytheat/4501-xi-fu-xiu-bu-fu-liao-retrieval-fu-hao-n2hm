from dataclasses import replace
import unittest

from wardrobetrim.settings import configuration, default_sample, read
from wardrobetrim.conservation_gate.contracts import Reader
from wardrobetrim.conservation_gate.service import amendments, restrict
from wardrobetrim.atelier_terms.service import prepare


class TestEligibilityRules(unittest.TestCase):
    def setUp(self):
        exemplar = read(default_sample())
        self.settings = configuration()
        raw = exemplar['query']
        self.demand = prepare(raw, clock=raw['at'], dictionary={}, settings=self.settings)
        self.now = raw['at']
        self.actor = Reader.decode(exemplar['reader'])
        original = exemplar['catalog'][0]
        self.card = {**original, 'roles':['public'], 'starts':self.demand.start, 'ends':self.demand.stop, 'attrs': {**original['attrs'], 'scope':None}}
        self.candidate = self.card['key']

    def flag(self, **values):
        return dict(key='authority-flag', action='block', axis='key', target=self.candidate, starts=self.now - 10,
                    ends=self.demand.stop + 5, subject='*', reason='CURRENT_HOLD') | values

    def judge(self, *flags, reader=None, request=None):
        book = amendments({}, list(flags)).data
        return restrict({self.candidate: self.card}, book, request or self.demand, reader or self.actor, self.now)

    def test_current_hold_applies_before_scoring(self):
        verdict = self.judge(self.flag())
        self.assertEqual(verdict.denied[self.candidate], 'CURRENT_HOLD')
        self.assertEqual(verdict.valid, {})

    def test_adjacent_window_does_not_block(self):
        # TRAP-23
        verdict = self.judge(self.flag(starts=self.demand.stop, ends=self.demand.stop+30))
        self.assertNotEqual(verdict.denied.get(self.candidate), 'CURRENT_HOLD')

    def test_personal_block_does_not_deny_another_reader(self):
        scoped = self.flag(subject='distinct-reader')
        verdict = self.judge(scoped)
        self.assertNotEqual(verdict.denied.get(self.candidate), 'CURRENT_HOLD')

    def test_scope_declared_without_grant_is_rejected(self):
        self.card['attrs']['scope'] = 'separate-desk'
        verdict = self.judge()
        self.assertIn(verdict.denied[self.candidate], ('SCOPE', 'OUTSIDE_WINDOW'))
        self.assertEqual(verdict.valid, {})

    def test_regional_condition_rejects_unrelated_record(self):
        result = self.judge(request=replace(self.demand, region='other-region'))
        self.assertEqual(result.denied[self.candidate], 'REGION')
