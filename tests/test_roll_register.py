from copy import deepcopy
import unittest

from wardrobetrim.settings import configuration, default_sample, read
from wardrobetrim.roll_register.service import amendments, restored
from wardrobetrim.textscan import tokens


class TestPublicationIndex(unittest.TestCase):
    def setUp(self):
        self.config = configuration()
        self.source = read(default_sample())['catalog']
        self.first = self.source[0]
        self.initial = amendments({}, self.source, self.config)

    def test_index_postings_follow_all_published_records(self):
        key = self.first['key']
        for word in tokens(self.first['title']):
            self.assertGreaterEqual(self.initial.data['postings'][word][key], 4)
        self.assertEqual(len(self.initial.accepted), len(self.source))

    def test_invalid_columns_and_duplicate_are_quarantined(self):
        it = deepcopy(self.first)
        it['attrs']['unknown'] = 'x'
        rewritten = amendments(self.initial.data, [it, self.first, self.first], self.config)
        self.assertEqual({row['reason'] for row in rewritten.rejected}, {'UNKNOWN_ATTRIBUTE', 'DUPLICATE_KEY'})
        self.assertEqual(rewritten.accepted, (self.first['key'],))

    def test_retire_removes_postings_for_the_identifier(self):
        key = self.first['key']
        retired = amendments(self.initial.data, [{'op':'retire', 'key':key}], self.config)
        self.assertNotIn(key, retired.data['rows'])
        self.assertTrue(all(key not in listing for listing in retired.data['postings'].values()))
        self.assertIn(key, retired.data['retired'])

    def test_restore_honors_current_tombstones(self):
        hidden = self.first['key']
        deleted = amendments(self.initial.data, [{'op':'retire', 'key':hidden}], self.config)
        picked = restored(self.initial.data, deleted.data)
        self.assertNotIn(hidden, picked['rows'])
        self.assertNotIn(hidden, {key for bundle in picked['postings'].values() for key in bundle})

    def test_overwritten_alias_is_not_left_in_incremental_index(self):
        unrelated = 'no-such-alias-890'
        first = deepcopy(self.first)
        first['aliases'] = [unrelated]
        patch = amendments(self.initial.data, [first], self.config).data
        self.assertEqual(patch['postings'][unrelated], {first['key']: 3})
        reverted = amendments(patch, [self.first], self.config).data
        self.assertNotIn(unrelated, reverted['postings'])
