"""Shift opening, carrier trade-off and evidence-completeness behaviour."""
import unittest

from sortfolio.counter import Counter
from sortfolio.logbook import Conflict, TrayLog, Unknown
from tests.fixtures import testing_book

# Training built so the seam alone is strongly discriminating: seam-present
# paper tickets must quarantine, seam-absent ones must restock, while tear
# evidence can still flip a fully checked QR ticket.
TRAIN = {'generation': 'g1', 'features': ['seam', 'tear'], 'shards': [
    {'key': 'desk-1', 'rows': [
        {'event': 'h1', 'generation': 'g1', 'state': 'train', 'label': 'hold', 'weight': 3, 'tags': ['seam', 'tear']},
        {'event': 'h2', 'generation': 'g1', 'state': 'train', 'label': 'hold', 'weight': 2, 'tags': ['seam']},
        {'event': 'h3', 'generation': 'g1', 'state': 'train', 'label': 'hold', 'weight': 1, 'tags': ['tear']},
        {'event': 'r1', 'generation': 'g1', 'state': 'train', 'label': 'release', 'weight': 1, 'tags': ['seam']},
        {'event': 'r2', 'generation': 'g1', 'state': 'train', 'label': 'release', 'weight': 4, 'tags': []},
        {'event': 'r3', 'generation': 'g1', 'state': 'train', 'label': 'release', 'weight': 3, 'tags': ['tear']},
        {'event': 'pad', 'generation': 'g1', 'state': 'pad', 'label': None, 'weight': 0, 'tags': []},
    ]}]}

UNEVEN = {'generation': 'g1', 'features': ['seam', 'tear'], 'shards': [
    {'key': 'desk-a', 'rows': [
        {'event': 'h1', 'generation': 'g1', 'state': 'train', 'label': 'hold', 'weight': 3, 'tags': ['seam', 'tear']},
        {'event': 'h2', 'generation': 'g1', 'state': 'train', 'label': 'hold', 'weight': 2, 'tags': ['seam']}]},
    {'key': 'desk-b', 'rows': [
        {'event': 'h3', 'generation': 'g1', 'state': 'train', 'label': 'hold', 'weight': 1, 'tags': ['tear']},
        {'event': 'r1', 'generation': 'g1', 'state': 'train', 'label': 'release', 'weight': 1, 'tags': ['seam']},
        # legal identical retransmission after a re-cut
        {'event': 'h2', 'generation': 'g1', 'state': 'train', 'label': 'hold', 'weight': 2, 'tags': ['seam']}]},
    {'key': 'desk-c', 'rows': [
        {'event': 'r2', 'generation': 'g1', 'state': 'train', 'label': 'release', 'weight': 4, 'tags': []},
        {'event': 'r3', 'generation': 'g1', 'state': 'train', 'label': 'release', 'weight': 3, 'tags': ['tear']}]},
    {'key': 'desk-d', 'rows': [
        {'event': 'pad', 'generation': 'g1', 'state': 'pad', 'label': None, 'weight': 0, 'tags': []}]},
]}


def full(cart, present, expected=None):
    if expected is None:
        expected = 'hold' if present else 'release'
    return {'cart': cart, 'observed': ['seam', 'tear'], 'present': list(present), 'expected': expected}


class TestFitDeterminism(unittest.TestCase):
    def setUp(self):
        self.counter, _ = testing_book(self)

    def test_repartition_and_legal_duplicates_keep_exact_model(self):
        whole = self.counter.do('fit', TRAIN)
        shards = self.counter.do('fit', UNEVEN)
        self.assertEqual(whole, shards)
        self.assertEqual(whole['class_mass'], {'hold': 6, 'release': 8})
        # pooled add-one: seam hits 5/6 hold, 1/8 release
        self.assertEqual(whole['conditional']['hold']['seam'], '3/4')
        self.assertEqual(whole['conditional']['release']['seam'], '1/5')

    def test_same_id_different_value_still_rejected(self):
        conflicting = {'generation': 'g1', 'features': ['seam', 'tear'], 'shards':
                       UNEVEN['shards'] + [{'key': 'desk-e', 'rows': [
                           {'event': 'h2', 'generation': 'g1', 'state': 'train', 'label': 'hold',
                            'weight': 9, 'tags': ['seam']}]}]}
        with self.assertRaisesRegex(ValueError, 'conflicting event h2'):
            self.counter.do('fit', conflicting)

    def test_witness_and_pad_never_join_training_mass(self):
        model = self.counter.do('fit', TRAIN)
        self.assertEqual(model['class_mass'], {'hold': 6, 'release': 8})


class TestObservedOnlyRouting(unittest.TestCase):
    def setUp(self):
        self.counter, _ = testing_book(self)
        self.model = self.counter.do('fit', TRAIN)

    def seal(self, mode, shift):
        self.counter.do('seal', {'shift': shift, 'mode': mode, 'model': self.model})

    def test_checked_negative_vs_unchecked_indicator_diverge_on_paper(self):
        self.seal('paper', 'paper-shift')
        present = {'shift': 'paper-shift', 'cart': 'p-hold', 'mode': 'paper',
                   'observed': ['seam'], 'present': ['seam']}
        absent = {'shift': 'paper-shift', 'cart': 'p-release', 'mode': 'paper',
                  'observed': ['seam'], 'present': []}
        held = self.counter.do('scan', present)
        freed = self.counter.do('scan', absent)
        # Exactly the seam factor is applied in both cases; tear is never read.
        self.assertEqual([f['tag'] for f in held['factors']], ['seam'])
        self.assertEqual([f['tag'] for f in freed['factors']], ['seam'])
        self.assertEqual(held['belt'], 'quarantine-lane')
        self.assertEqual(freed['belt'], 'restock-belt')
        self.assertTrue(all(f['present'] for f in held['factors']))
        self.assertFalse(any(f['present'] for f in freed['factors']))
        for receipt in (held, freed):
            self.assertEqual(receipt['mode'], 'paper')
            self.assertEqual(receipt['reader_mode'], 'paper')

    def test_full_qr_negative_tear_changes_the_route_but_omitted_tear_does_not(self):
        self.seal('qr', 'qr-shift')
        complete = {'shift': 'qr-shift', 'cart': 'q1', 'mode': 'qr',
                    'observed': ['seam', 'tear'], 'present': ['seam']}
        routed = self.counter.do('scan', complete)
        self.assertEqual([f['tag'] for f in routed['factors']], ['seam', 'tear'])
        # seam present but tear checked-absent actively multiplies a miss factor
        self.assertEqual(routed['belt'], 'review-cart')

        self.seal('paper', 'paper-shift')
        partial = {'shift': 'paper-shift', 'cart': 'q2', 'mode': 'paper',
                   'observed': ['seam'], 'present': ['seam']}
        paper_route = self.counter.do('scan', partial)
        # The paper reader never reads tear: no negative factor is invented, so
        # the same seam-present evidence keeps the cart on the quarantine path.
        self.assertEqual(paper_route['belt'], 'quarantine-lane')
        self.assertEqual(len(paper_route['factors']), 1)
        self.assertNotEqual(routed['odds'], paper_route['odds'])

    def test_decision_and_readback_share_one_exact_result(self):
        self.seal('paper', 'paper-shift')
        ticket = {'shift': 'paper-shift', 'cart': 'p-hold', 'mode': 'paper',
                  'observed': ['seam'], 'present': ['seam']}
        receipt = self.counter.do('scan', ticket)
        self.assertEqual(receipt, self.counter.do('read', {'shift': 'paper-shift', 'cart': 'p-hold'}))
        # a second, conflicting scan is refused; the same ticket cannot be re-dispatched
        with self.assertRaises(Conflict):
            self.counter.do('scan', dict(ticket, present=[]))
        repeat = self.counter.do('scan', ticket)
        self.assertEqual(repeat, receipt)


class TestShiftOpening(unittest.TestCase):
    def setUp(self):
        self.counter, self.path = testing_book(self)
        self.model = self.counter.do('fit', TRAIN)

    def request(self, shift='open-1', quality=None, pending=None):
        if quality is None:
            quality = [full('qa-hold', ['seam', 'tear']), full('qa-release', [])]
        if pending is None:
            pending = [
                {'cart': 'old-auto', 'mode': 'paper', 'observed': ['seam'], 'present': []},
                {'cart': 'old-manual', 'mode': 'paper', 'observed': ['seam'], 'present': ['seam']},
                {'cart': 'new-auto', 'mode': 'qr', 'observed': ['seam', 'tear'], 'present': ['seam', 'tear']},
                {'cart': 'new-manual', 'mode': 'qr', 'observed': ['seam', 'tear'], 'present': []},
            ]
        return {'shift': shift, 'model': self.model, 'quality': quality, 'pending': pending}

    def test_opening_picks_carrier_that_keeps_most_automatic_actions(self):
        body = self.request()
        reply = self.counter.do('open-shift', body)
        self.assertEqual(reply['state'], 'sealed')
        opening = reply['opening']
        self.assertEqual(opening['mode'], 'qr')
        selection = opening['selection']
        by_mode = {option['mode']: option for option in selection['options']}
        # QR card: two full QR tickets automatic, both paper tickets go manual.
        self.assertEqual(by_mode['qr']['automatic_count'], 2)
        self.assertEqual(by_mode['qr']['manual_count'], 2)
        # Paper card: two seam tickets automatic, both QR tickets deferred.
        self.assertEqual(by_mode['paper']['automatic_count'], 2)
        self.assertEqual(by_mode['paper']['manual_count'], 2)
        # Tie broken toward the full-evidence QR reader.
        self.assertEqual(selection['chosen_mode'], 'qr')
        preserved = {row['cart'] for row in selection['preserved_actions']}
        deferred = {row['cart'] for row in selection['deferred_to_manual']}
        self.assertEqual(preserved, {'new-auto', 'new-manual'})
        self.assertEqual(deferred, {'old-auto', 'old-manual'})

    def test_paper_wins_when_more_paper_tickets_wait(self):
        pending = [
            {'cart': 'o1', 'mode': 'paper', 'observed': ['seam'], 'present': []},
            {'cart': 'o2', 'mode': 'paper', 'observed': ['seam'], 'present': ['seam']},
            {'cart': 'o3', 'mode': 'paper', 'observed': ['seam'], 'present': []},
            {'cart': 'n1', 'mode': 'qr', 'observed': ['seam', 'tear'], 'present': ['seam', 'tear']},
        ]
        reply = self.counter.do('open-shift', self.request(shift='open-2', pending=pending))
        self.assertEqual(reply['opening']['mode'], 'paper')
        deferred = {row['cart'] for row in reply['opening']['selection']['deferred_to_manual']}
        self.assertEqual(deferred, {'n1'})

    def test_manual_tickets_remain_visible_in_scan_receipts(self):
        self.counter.do('open-shift', self.request())
        paper_ticket = {'shift': 'open-1', 'cart': 'old-auto', 'mode': 'paper',
                        'observed': ['seam'], 'present': []}
        receipt = self.counter.do('scan', paper_ticket)
        self.assertEqual(receipt['belt'], 'review-cart')
        self.assertEqual(receipt['reason'], 'carrier-unavailable')
        self.assertEqual(receipt['mode'], 'paper')
        self.assertEqual(receipt['reader_mode'], 'qr')
        self.assertNotIn('odds', receipt)

    def test_qc_sheet_replays_independently_and_failure_does_not_occupy_shift(self):
        bad_quality = [full('qa-hold', ['seam', 'tear']), full('qa-release', ['seam', 'tear'])]
        with self.assertRaisesRegex(ValueError, 'quality control'):
            self.counter.do('open-shift', self.request(shift='blocked', quality=bad_quality))
        with self.assertRaises(Unknown):
            self.counter.do('card', {'shift': 'blocked'})
        with self.assertRaises(Unknown):
            self.counter.do('shift-opening', {'shift': 'blocked'})

    def test_qc_needs_confirmed_hold_and_release_and_disjoint_carts(self):
        only_hold = [full('qa-hold', ['seam', 'tear'])]
        with self.assertRaisesRegex(ValueError, 'quality control'):
            self.counter.do('open-shift', self.request(shift='blocked-2', quality=only_hold))
        overlap = [
            {'cart': 'old-auto', 'observed': ['seam', 'tear'], 'present': [], 'expected': 'release'},
            full('qa-hold', ['seam', 'tear']),
        ]
        with self.assertRaisesRegex(ValueError, 'quality control'):
            self.counter.do('open-shift', self.request(shift='blocked-3', quality=overlap))

    def test_opening_persists_and_supports_normal_scan_read_and_report_after_restart(self):
        self.counter.do('open-shift', self.request())
        ticket = {'shift': 'open-1', 'cart': 'new-auto', 'mode': 'qr',
                  'observed': ['seam', 'tear'], 'present': ['seam', 'tear']}
        receipt = self.counter.do('scan', ticket)
        restarted = Counter(TrayLog(self.path))
        opening = restarted.do('shift-opening', {'shift': 'open-1'})
        self.assertEqual(opening['card_fingerprint'],
                         restarted.do('card', {'shift': 'open-1'})['fingerprint'])
        self.assertEqual(opening['quality']['state'], 'approved')
        self.assertEqual(restarted.do('read', {'shift': 'open-1', 'cart': 'new-auto'}), receipt)
        report = restarted.do('floor-report', {'shift': 'open-1'})
        self.assertEqual(report['clean'], 1)
        self.assertEqual(report['card']['positions'], ['seam', 'tear'])

    def test_repeated_opening_is_idempotent_and_conflicting_seal_refused(self):
        body = self.request()
        first = self.counter.do('open-shift', body)
        again = self.counter.do('open-shift', body)
        self.assertEqual(first, again)
        other = self.request()
        other['model']['class_mass'] = {'hold': 7, 'release': 8}
        with self.assertRaises(Conflict):
            self.counter.do('open-shift', other)

    def test_pending_carts_must_be_unique_and_valid(self):
        bad = self.request(shift='bad')
        bad['pending'].append(dict(bad['pending'][0]))
        with self.assertRaisesRegex(ValueError, 'repeated cart'):
            self.counter.do('open-shift', bad)

    def test_plan_preview_seals_nothing(self):
        preview = self.counter.do('plan-opening', self.request())
        self.assertEqual(preview['state'], 'planned')
        with self.assertRaises(Unknown):
            self.counter.do('card', {'shift': 'open-1'})

    def test_legacy_seal_entries_remain_available(self):
        self.counter.do('seal', {'shift': 'legacy', 'mode': 'paper', 'model': self.model})
        with self.assertRaises(Unknown):
            self.counter.do('shift-opening', {'shift': 'legacy'})
        self.assertEqual(self.counter.do('reader-plan', {'shift': 'legacy'})['header'], 'SEAM')


class TestCrossShiftReaderChange(unittest.TestCase):
    def setUp(self):
        self.counter, self.path = testing_book(self)
        self.model = self.counter.do('fit', TRAIN)

    def test_old_receipts_read_back_under_original_shift_after_card_change(self):
        first = {'shift': 'morning', 'mode': 'paper', 'model': self.model}
        self.counter.do('seal', first)
        paper_ticket = {'shift': 'morning', 'cart': 'c-1', 'mode': 'paper',
                        'observed': ['seam'], 'present': ['seam']}
        morning_receipt = self.counter.do('scan', paper_ticket)
        self.assertEqual(morning_receipt['belt'], 'quarantine-lane')

        second = {'shift': 'evening', 'mode': 'qr', 'model': self.model}
        self.counter.do('seal', second)
        qr_ticket = {'shift': 'evening', 'cart': 'c-2', 'mode': 'qr',
                     'observed': ['seam', 'tear'], 'present': ['seam', 'tear']}
        evening_receipt = self.counter.do('scan', qr_ticket)

        restarted = Counter(TrayLog(self.path))
        self.assertEqual(restarted.do('read', {'shift': 'morning', 'cart': 'c-1'}), morning_receipt)
        self.assertEqual(restarted.do('read', {'shift': 'evening', 'cart': 'c-2'}), evening_receipt)
        morning_report = restarted.do('floor-report', {'shift': 'morning'})
        self.assertEqual(morning_report['card']['header'], 'SEAM')
        self.assertEqual(restarted.do('floor-report', {'shift': 'evening'})['card']['header'], 'FULL')
