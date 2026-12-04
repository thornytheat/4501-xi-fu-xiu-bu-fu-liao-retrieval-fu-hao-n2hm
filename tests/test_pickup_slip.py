from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from wardrobetrim.storage import CHANNELS, Database, Fault
from wardrobetrim.conservation_gate.contracts import Reader
from wardrobetrim.pickup_slip.audit import load, previous, retry
from wardrobetrim.pickup_slip.contracts import Binding, audience
from wardrobetrim.pickup_slip.service import persist


class TestSlipSurvivesUntilBundleChanges(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Database(Path(temporary.name)/'slip.db')
        self.actor = Reader('operator', ('public','reader'))
        self.raw = {'text': '本日事项', 'id': 'plan-origin'}
        self.plan = [{'stock': 'HT-A101', 'cuts': 2, 'issue_cm': 180, 'pieces': [90, 90]}]
        with self.store.transaction(write=True) as ledger:
            heads = {name: ledger.append(name, 0, 20, {}, 'start') for name in CHANNELS}
            from wardrobetrim.storage import fingerprint
            from wardrobetrim.pickup_slip.audit import window_digest, outcome_marker
            self.binding = Binding.for_editions(heads, window='access-window')
            body = {'id': 'plan-origin', 'query': {'normalized': '本日事项'}, 'decision': {},
                    'live_binding': self.binding.digest(), 'trim_lots': self.plan,
                    'pickup': {'cut_plan': self.plan}}
            body['trace'] = {'form': 'trim_lots', 'issued_at': 32, 'result_digest': outcome_marker(body)}
            ledger.put_receipt('plan-origin', audience(self.actor), fingerprint(self.raw), self.binding.digest(),
                               body, 32, plan=fingerprint(self.plan), window=window_digest(self.binding),
                               request_body=self.raw)

    def moved_binding(self):
        # A register revision changed while the printed bundle did not.
        bumped = dict(self.binding.catalog, revision=self.binding.catalog['revision'] + 1)
        return Binding(bumped, self.binding.dictionary, self.binding.policy, self.binding.signals, 'access-window')

    def test_register_move_keeps_the_slip_when_bundle_is_unchanged(self):
        # TRAP-54: the old slip is only void when the preferred bundle moves.
        from wardrobetrim.pickup_slip.audit import readback
        with self.store.transaction(read=True) as ledger:
            view = readback(ledger, 'plan-origin', self.actor, self.moved_binding(), lambda raw: list(self.plan))
        self.assertEqual(view['pickup']['cut_plan'], self.plan)

    def test_register_move_expires_the_slip_when_bundle_changes(self):
        from wardrobetrim.pickup_slip.audit import readback
        changed = [{'stock': 'HT-A102', 'cuts': 2, 'issue_cm': 180, 'pieces': [90, 90]}]
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            readback(ledger, 'plan-origin', self.actor, self.moved_binding(), lambda raw: changed)
        self.assertEqual(error.exception.reason, 'RECEIPT_EXPIRED')

    def test_changed_access_window_expires_the_slip(self):
        from wardrobetrim.pickup_slip.audit import readback
        shifted = Binding(self.binding.catalog, self.binding.dictionary, self.binding.policy, self.binding.signals,
                          'other-window')
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            readback(ledger, 'plan-origin', self.actor, shifted, lambda raw: list(self.plan))
        self.assertEqual(error.exception.reason, 'RECEIPT_EXPIRED')

    def test_live_binding_is_still_the_primary_evidence(self):
        from wardrobetrim.pickup_slip.audit import readback
        with self.store.transaction(read=True) as ledger:
            view = readback(ledger, 'plan-origin', self.actor, self.binding, lambda raw: list(self.plan))
        self.assertEqual(view['pickup']['cut_plan'], self.plan)


class TestReceiptGuard(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Database(Path(temporary.name)/'proof.db')
        self.actor = Reader('operator', ('public','reader'))
        self.raw = {'text': '本日事项', 'id': 'receipt-origin'}
        with self.store.transaction(write=True) as ledger:
            heads = {name: ledger.append(name, 0, 20, {}, 'start') for name in CHANNELS}
            self.binding = Binding.for_editions(heads)
            from wardrobetrim.storage import fingerprint
            ledger.put_receipt('receipt-origin', audience(self.actor), fingerprint(self.raw), self.binding.digest(),
                               {'id':'receipt-origin','query':{'normalized':'本日事项'},'context':{'sector':'east'}}, 32)

    def test_readback_binds_reader_and_role(self):
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            load(ledger,'receipt-origin',Reader('operator'),self.binding)
        self.assertEqual(error.exception.reason,'RECEIPT_MISSING')

    def test_reverification_rejects_changed_document_window(self):
        # TRAP-54
        fresh = Binding(self.binding.catalog,self.binding.dictionary,self.binding.policy,self.binding.signals,'access-window-moved')
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            load(ledger,'receipt-origin',self.actor,fresh)
        self.assertEqual(error.exception.reason,'RECEIPT_EXPIRED')

    def test_missing_label_is_not_reused_as_dialogue_context(self):
        with self.store.transaction(read=True) as ledger:
            self.assertEqual(previous(ledger,'missing-id',self.actor,self.binding),(None,'unavailable'))

    def test_exact_same_input_is_replayed(self):
        with self.store.transaction(read=True) as ledger:
            view = retry(ledger,'receipt-origin',self.raw,self.actor,self.binding)
        self.assertEqual(view['query']['normalized'],'本日事项')

    def test_new_body_cannot_overwrite_previous_receipt(self):
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            retry(ledger,'receipt-origin',dict(self.raw,text='明日事项'),self.actor,self.binding)
        self.assertEqual(error.exception.reason,'REQUEST_ID_CONFLICT')
