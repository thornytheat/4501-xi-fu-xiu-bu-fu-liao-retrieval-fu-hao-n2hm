import unittest

from wardrobetrim.settings import configuration, default_sample, read
from wardrobetrim.storage import Fault
from wardrobetrim.atelier_terms.service import amendments, prepare


class TestQueryUnderstanding(unittest.TestCase):
    def setUp(self):
        self.config = configuration()
        initial = read(default_sample())
        self.request = initial['query']
        self.clock = self.request['at']
        self.terms = initial['dictionary']

    def rewrite(self, text, rules):
        version = amendments({}, rules).data
        return prepare({**self.request, 'text': text}, clock=self.clock, dictionary=version, settings=self.config)

    def test_rewrites_using_live_dictionary(self):
        query = self.rewrite(self.terms[0]['from'], self.terms)
        self.assertEqual(query.changes[0]['replacement'], self.terms[0]['to'])
        self.assertIn(self.terms[0]['to'].split()[0], query.terms)

    def test_overlapping_dictionary_priority_is_deterministic(self):
        # TRAP-19
        original = self.terms[0]
        new = dict(original, key='counter-register', priority=93, to='第九试办册')
        as_written = self.rewrite(original['from'], [original, new])
        reversed_ = self.rewrite(original['from'], [new, original])
        self.assertEqual(as_written.changes, reversed_.changes)
        self.assertEqual(as_written.changes[0]['rule'], 'counter-register')

    def test_normalized_phrase_keeps_original_unicode_span(self):
        # TRAP-45
        raw = ' ✦ Ｃafe\u0301，照录'
        result = self.rewrite(raw, [{'key':'accent', 'from':'Café', 'to':'手工档'}])
        self.assertEqual(len(result.changes), 1)
        change = result.changes[0]
        left, right = change['span']
        self.assertEqual(raw.strip()[left:right], 'Ｃafe\u0301')
        self.assertEqual(change['original'], 'Ｃafe\u0301')

    def test_expired_alias_is_no_longer_applied(self):
        original = dict(self.terms[0], ends=self.clock)
        query = self.rewrite(original['from'], [original])
        self.assertEqual(query.changes, ())

    def test_unknown_filter_is_rejected(self):
        payload = dict(self.request, filters={'not-a-declared-column': True})
        with self.assertRaises(Fault) as caught:
            prepare(payload, clock=self.clock, dictionary={}, settings=self.config)
        self.assertEqual(caught.exception.reason, 'UNKNOWN_FILTER')
