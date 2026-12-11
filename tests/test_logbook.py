from concurrent.futures import ThreadPoolExecutor
import unittest

from sortfolio.counter import Counter
from sortfolio.logbook import Conflict, TrayLog, Unknown, compare_snapshots
from tests.fixtures import card, testing_book, ticket


class TestLogbook(unittest.TestCase):
    def setUp(self):
        self.counter,self.path = testing_book(self)

    def test_persisted_seal_and_actual_outcomes_read_after_restart(self):
        promised = self.counter.do('seal',card())
        reading = self.counter.do('scan',ticket(present=['tear']))
        next_session = Counter(TrayLog(self.path))
        self.assertEqual(next_session.do('card',{'shift':'early'}),promised)
        self.assertEqual(next_session.do('read',ticket()),reading)
        self.assertEqual(reading['belt'],'quarantine-lane')

    def test_same_shift_cannot_attach_second_cartridge(self):
        installed = self.counter.do('seal',card())
        self.assertEqual(self.counter.do('seal',card()),installed)
        with self.assertRaisesRegex(Conflict,'already sealed'):
            self.counter.do('seal',card('paper'))
        self.assertEqual(self.counter.do('card',{'shift':'early'})['mode'],'qr')

    def test_retry_only_replays_one_result_with_sorted_evidence(self):
        self.counter.do('seal',card())
        body = ticket(present=['tear','seam'])
        first = self.counter.do('scan',body)
        repeat = dict(body,present=['seam','tear'],observed=['tear','seam'])
        self.assertEqual(self.counter.do('scan',repeat),first)
        self.assertEqual(self.counter.do('check-db',{})['receipts'],1)
        with self.assertRaisesRegex(Conflict,'conflicts'):
            self.counter.do('scan',dict(body,present=['tear']))

    def test_concurrent_opposing_modes_produce_single_committed_seal(self):
        def release(mode):
            station = Counter(TrayLog(self.path))
            try:
                return station.do('seal',card(mode))['mode']
            except Conflict:
                return None
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(release,['qr','paper']))
        installed = [mode for mode in outcomes if mode]
        self.assertEqual(len(installed),1)
        self.assertEqual(self.counter.do('card',{'shift':'early'})['mode'],installed[0])

    def test_unknown_shift_and_cart_cannot_create_receipts(self):
        with self.assertRaisesRegex(Unknown,'no sealed'):
            self.counter.do('scan',ticket())
        self.counter.do('seal',card())
        with self.assertRaisesRegex(Unknown,'no cart'):
            self.counter.do('read',ticket())
        self.assertEqual(self.counter.do('check-db',{})['receipts'],0)

    def test_receipt_verifies_source_and_result_fingerprint_on_read(self):
        self.counter.do('seal',card())
        self.counter.do('scan',ticket(present=['tear']))
        with self.counter.store.session(write=True) as db:
            db.execute('UPDATE receipts SET fingerprint=? WHERE cart=?',('changed','three'))
        with self.assertRaisesRegex(ValueError,'does not match'):
            self.counter.do('read',ticket())
        with self.assertRaisesRegex(ValueError,'failed integrity'):
            self.counter.do('snapshot',{'shift':'early'})

    def test_pagination_carries_insertion_order_and_shift_scope(self):
        self.counter.do('seal',card())
        self.counter.do('seal',card(shift='late'))
        self.counter.do('scan',ticket('first'))
        self.counter.do('scan',ticket('mid',shift='late'))
        self.counter.do('scan',ticket('last'))
        slice_one = self.counter.do('receipts',{'shift':'early','limit':1})
        slice_two = self.counter.do('receipts',{'shift':'early','after':slice_one['next']})
        self.assertEqual([row['cart'] for row in slice_two['carts']],['last'])
        self.assertEqual(self.counter.do('floor-report',{'shift':'early'})['clean'],2)

    def test_snapshot_change_lists_reassigned_cart_and_new_shift(self):
        self.counter.do('seal',card())
        self.counter.do('seal',card('paper','late'))
        self.counter.do('scan',ticket())
        self.counter.do('scan',ticket(shift='late'))
        first = self.counter.do('snapshot',{'shift':'early'})
        second = self.counter.do('snapshot',{'shift':'late'})
        diff = compare_snapshots(first,second)
        self.assertEqual(diff['changed'],[{'cart':'three','previous':'restock-belt','updated':'review-cart'}])
        with self.assertRaisesRegex(ValueError,'invalid snapshot stamp'):
            compare_snapshots(first,dict(second,stamp='missing'))
