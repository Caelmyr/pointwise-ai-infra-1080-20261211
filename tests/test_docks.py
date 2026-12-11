import unittest

from sortfolio.cards import Seal
from sortfolio.docks import (Ticket, destination_plan, pallet, preview_tray, reconcile,
                             scanner_repair, sort_cart, transfer_round, unload)
from tests.fixtures import card, ticket


class TestDocks(unittest.TestCase):
    def test_card_detects_other_carrier_before_any_routing_scores(self):
        active = Seal.load(card('qr'))
        result = sort_cart(active, Ticket.load(ticket(mode='paper')))
        self.assertEqual(result['belt'], 'review-cart')
        self.assertEqual(result['reason'], 'carrier-unavailable')
        self.assertNotIn('odds',result)
        self.assertEqual(result['card_fingerprint'],active.wire()['fingerprint'])

    def test_reader_rejects_contradictory_present_marks_or_wrong_scope(self):
        with self.assertRaisesRegex(ValueError,'no observation'):
            Ticket.load(ticket(mode='paper',present=['tear']))
        with self.assertRaisesRegex(ValueError,'exactly the seam'):
            Ticket.load(dict(ticket(mode='paper'),observed=[]))
        missing = Ticket.load(dict(ticket(),observed=['seam']))
        with self.assertRaisesRegex(ValueError,'reader plan'):
            sort_cart(Seal.load(card()),missing)

    def test_ticket_cannot_be_scored_on_another_shift(self):
        with self.assertRaisesRegex(ValueError,'another shift'):
            sort_cart(Seal.load(card()),Ticket.load(ticket(shift='next')))

    def test_repeated_preview_has_one_receipt_identity(self):
        labels = [ticket(present=['tear']), ticket(present=['tear']), ticket('second',present=[])]
        preview = preview_tray(Seal.load(card()),labels)
        self.assertEqual([result['belt'] for result in preview], ['quarantine-lane','restock-belt'])
        with self.assertRaisesRegex(ValueError,'conflicts'):
            preview_tray(Seal.load(card()), [labels[0],ticket()])

    def test_belt_report_preserves_misplaced_and_unlisted_carts(self):
        expected = [{'cart':'a','belt':'restock-belt'}, {'cart':'b','belt':'quarantine-lane'},
                    {'cart':'missing','belt':'review-cart'}]
        observed = [expected[0],{'cart':'b','belt':'restock-belt'},{'cart':'z','belt':'review-cart'}]
        result = reconcile(expected,observed)
        self.assertEqual(result['matched'], {'restock-belt':1})
        self.assertEqual(result['missing'],['missing'])
        self.assertEqual(result['unlisted'],['z'])
        self.assertEqual(result['misplaced'][0]['observed'],['restock-belt'])

    def test_capacity_retains_belt_order_for_waiting_carts(self):
        outputs = [{'cart':key,'belt':'restock-belt'} for key in ['a','c','b']]
        limits = dict.fromkeys(['restock-belt','quarantine-lane','review-cart'],1)
        report = transfer_round(outputs,limits)
        self.assertEqual(report['loaded'][0]['cart_ids'],['a'])
        self.assertEqual([row['cart'] for row in report['waiting']],['c','b'])
        with self.assertRaisesRegex(ValueError,'repeated cart'):
            destination_plan(outputs + outputs[:1])

    def test_scanner_correction_does_not_double_count_a_resent_read(self):
        a = {'cart':'checked','belt':'review-cart'}
        sound = {'reader':'w','observed':[a]}
        received = scanner_repair([a],[sound,sound,dict(sound,reader='x')])
        self.assertTrue(received['clean'])
        self.assertEqual(received['repeated_readers'],1)
        self.assertEqual(received['matched'], {'review-cart':1})
        with self.assertRaisesRegex(ValueError,'conflicting reports'):
            scanner_repair([a],[sound,dict(sound,observed=[])])

    def test_pallet_requires_bound_receipts_and_verified_unload(self):
        active = Seal.load(card())
        rows = [sort_cart(active,Ticket.load(ticket(key))) for key in ('west','east')]
        shipment = pallet(rows,'restock-belt')
        self.assertEqual(shipment['items'],['east','west'])
        self.assertEqual(unload(shipment,['east','east','abroad'])['missing'],['west'])
        self.assertTrue(unload(shipment,['east','west'])['closed'])
        with self.assertRaisesRegex(ValueError,'damaged'):
            unload(dict(shipment,items=['east']),['east'])
        with self.assertRaisesRegex(ValueError,'mix card stamps'):
            pallet([rows[0],dict(rows[1],card_fingerprint='a'*64)],'restock-belt')
