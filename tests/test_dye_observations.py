from copy import deepcopy
import unittest

from wardrobetrim.settings import configuration, default_sample, read
from wardrobetrim.dye_observations.contracts import Observation
from wardrobetrim.dye_observations.history import History
from wardrobetrim.dye_observations.service import amendments


class TestObservations(unittest.TestCase):
    def setUp(self):
        self.config = configuration()
        self.raw = read(default_sample())['signals'][0]
        self.published = amendments({}, [self.raw], self.config).data

    def test_excludes_future_and_late_observation(self):
        # TRAP-42
        observed = self.raw['arrived'] - 1
        series = History(self.published, observed)
        self.assertFalse(series.available(self.raw['subject']))
        self.assertEqual(series.missing_reason(self.raw['subject']), 'SIGNAL_NOT_YET_ARRIVED')
        arrived = History(self.published, observed+1)
        self.assertEqual(arrived.available(self.raw['subject'])[0].key, self.raw['key'])

    def test_schema_change_fails_one_row(self):
        bad = dict(self.raw, key='bad-schema', schema='other-system')
        result = amendments({}, [bad, self.raw], self.config)
        self.assertEqual(result.accepted, (self.raw['key'],))
        self.assertEqual(result.rejected[0]['reason'], 'UNKNOWN_SIGNAL_SCHEMA')

    def test_inverted_receipt_time_is_quarantined(self):
        bad = dict(self.raw, key='bad-time', arrived=self.raw['sampled']-1)
        result = amendments({}, [bad], self.config)
        self.assertFalse(result.accepted)
        self.assertEqual(result.rejected[0]['reason'], 'ARRIVAL_ORDER')

    def test_published_observation_cannot_be_reassigned(self):
        other = dict(self.raw, subject='unregistered-replacement-subject')
        detail = amendments(self.published, [other], self.config)
        self.assertEqual(detail.data, self.published)
        self.assertEqual(detail.rejected[0]['reason'], 'SIGNAL_IMMUTABLE')

    def test_horizon_boundary_keeps_sample_at_exact_start(self):
        timeline = History(self.published, self.raw['arrived'] + 25)
        self.assertEqual(len(timeline.past(self.raw['subject'], self.raw['sampled'])), 1)
        self.assertEqual(len(timeline.past(self.raw['subject'], self.raw['sampled'] + 1)), 0)
