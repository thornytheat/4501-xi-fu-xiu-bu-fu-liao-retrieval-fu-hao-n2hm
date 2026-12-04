from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from wardrobetrim.desk import SearchDesk
from wardrobetrim.server import HttpService
from wardrobetrim.settings import QUERY_ROUTE, configuration, default_sample, disturbance_sample, read
from wardrobetrim.storage import Fault
from wardrobetrim.conservation_gate.contracts import Reader


class TestRegisterWorkflow(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/'state.sqlite3'
        self.source, self.wave = read(default_sample()), read(disturbance_sample())
        self.desk = self.open()
        self.desk.seed()
        self.actor = Reader.decode(self.source['reader'])
        self.output = configuration()['result']

    def open(self):
        return SearchDesk(self.path, clock=lambda: self.wave['clock'])

    def keys(self, receipt):
        return {item.get('key') or item.get('source_id') or item.get('id') for item in receipt[self.output]}

    def test_versioned_dirty_workflow_changes_business_result_after_restart(self):
        before = self.desk.query(self.source['query'], self.actor)
        self.assertIn('HT-A101', self.keys(before))
        change_log = [self.desk.apply(step['action'], step['payload']) for step in self.wave['steps']]
        reasons = {case['reason'] for bundle in change_log for case in bundle.get('rejected', ())}
        self.assertTrue({'UNKNOWN_ATTRIBUTE','DUPLICATE_KEY','UNKNOWN_SIGNAL_SCHEMA','ARRIVAL_ORDER'} <= reasons)
        reopened = self.open()
        after = reopened.query(self.wave['query'], self.actor)
        self.assertTrue(self.keys(after))
        self.assertNotIn('HT-A101', self.keys(after))
        self.assertEqual(after['editions']['signals']['revision'],2)
        self.assertEqual(after, reopened.receipt(after['id'], self.actor))
        self.assertGreater(after['editions']['catalog']['revision'], before['editions']['catalog']['revision'])
        self.assertNotEqual(before['live_binding'],after['live_binding'])
        self.assertEqual(self.wave['query'].get('prior') and after['query']['context'], None)
        with self.assertRaises(Fault) as stale:
            reopened.receipt(before['id'], self.actor)
        self.assertEqual(stale.exception.reason,'RECEIPT_EXPIRED')
        self.assertIn('斜纹衬', after['query']['normalized'])
        self.assertEqual(after['editions']['dictionary']['revision'], 2)

    def test_two_prepared_changes_do_not_overwrite_each_other(self):
        # TRAP-26
        base = next(step['payload'] for step in self.wave['steps'] if step['payload']['ticket']=='counter-revision')
        for name in ('one','two'):
            self.desk.apply('stage', dict(base,ticket=name))

        def publish(name):
            try:
                return self.open().apply('publish',{'ticket':name,'effective':self.wave['clock']-40})['state']
            except Fault as rejected:
                return rejected.reason

        with ThreadPoolExecutor(2) as pool:
            states = set(pool.map(publish, ('one','two')))
        self.assertEqual(states,{'released','REVISION_CONFLICT'})
        revisions = self.desk.editions('catalog')['catalog']
        self.assertEqual([edition['revision'] for edition in revisions],[2, 1])

    def test_cancelled_workorder_never_activates(self):
        changes = next(step['payload'] for step in self.wave['steps'] if step['payload']['ticket']=='counter-revision')
        self.desk.apply('stage',changes)
        self.desk.apply('cancel',{'ticket':changes['ticket']})
        with self.assertRaises(Fault) as fault:
            self.desk.apply('publish',{'ticket':changes['ticket'],'effective':self.wave['clock']})
        self.assertEqual(fault.exception.reason,'DRAFT_NOT_PUBLISHABLE')
        self.assertEqual(len(self.desk.editions('catalog')['catalog']),1)

    def test_http_adapter_derives_reader_from_credentials(self):
        http = HttpService(self.desk, 'operation-write', {'reader-session': self.source['reader']})
        output = http.dispatch('POST', QUERY_ROUTE, self.source['query'], 'Bearer reader-session')
        self.assertIn('HT-A101', self.keys(output))
        with self.assertRaises(Fault) as denied:
            http.dispatch('POST','/api/changes/cancel',{'ticket':'missing'})
        self.assertEqual(denied.exception.status, 403)
        self.assertIn(f'POST {QUERY_ROUTE}',http.dispatch('GET','/routes')['routes'])

    def test_current_query_cannot_request_a_future_generation(self):
        with self.assertRaises(Fault) as rejected:
            self.desk.query(dict(self.source['query'], at=self.wave['clock']+1), self.actor)
        self.assertEqual(rejected.exception.reason,'FUTURE_QUERY')
