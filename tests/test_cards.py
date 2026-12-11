import unittest

from sortfolio.cards import Model, Seal, available_cards, compare, crates, handover, portable_size, unpack
from tests.fixtures import card, model


class TestCards(unittest.TestCase):
    def test_canonical_images_ignore_indicator_order_and_fraction_alias(self):
        request = card()
        first = Seal.load(request).wire()
        request['model']['features'].reverse()
        request['model']['conditional']['hold']['seam'] = '6/10'
        previous = Seal.load(request).wire()
        self.assertEqual(previous,first)
        self.assertEqual(Seal.recover('early',first).mode,'qr')

    def test_verify_shipment_refuses_unknown_or_rehashed_invalid_card(self):
        image = Seal.load(card()).wire()
        with self.assertRaisesRegex(ValueError, 'match its seal'):
            Seal.recover('early',dict(image,mode='paper'))
        with self.assertRaisesRegex(ValueError, 'match its seal'):
            Seal.recover('later',image)

    def test_card_model_requires_full_finite_probabilities(self):
        for shade in ('0','1','1/0','0.8',2):
            candidate = model()
            candidate['conditional']['release']['seam'] = shade
            with self.subTest(shade=shade), self.assertRaises(ValueError):
                Model.load(candidate)
        dropped = model()
        del dropped['conditional']['hold']['tear']
        with self.assertRaisesRegex(ValueError, 'incomplete model'):
            Model.load(dropped)

    def test_reader_carrier_coverage_governs_print_layout(self):
        self.assertEqual(Seal.load(card('paper')).print_spec()['positions'], ['seam'])
        self.assertEqual(Seal.load(card('qr')).print_spec()['positions'], ['seam','tear'])
        converted = compare(card('paper'),card('qr','later'))
        self.assertEqual(converted['new_indicators'], ['tear'])
        self.assertTrue(converted['same_training_generation'])

    def test_shipping_stamp_valid_and_conflicting_shift_rejected(self):
        image = crates([card('qr','later'),card('paper'),card('paper')])
        self.assertEqual([item['shift'] for item in image['contents']], ['early','later'])
        self.assertEqual(unpack(image,'early')['mode'],'paper')
        with self.assertRaisesRegex(ValueError,'stamp mismatch'):
            unpack(dict(image,stamp='changed'),'early')
        with self.assertRaisesRegex(ValueError, 'conflicting cards'):
            crates([card('paper'),card('qr')])

    def test_reader_storage_limit_is_inclusive_and_reports_size(self):
        candidate = card()
        image = portable_size(candidate)
        self.assertGreater(image['bytes'],0)
        length = image['bytes']
        self.assertEqual(available_cards([candidate],length)['cards'][0]['state'],'storable')
        self.assertEqual(available_cards([candidate],length-1)['cards'][0]['state'],'exceeds-reader-budget')

    def test_cross_shift_loader_keeps_both_header_and_revision(self):
        unchanged = card('paper')
        replacement = dict(card('qr','new','next-generation'),mark='door-reader')
        change = handover(unchanged,replacement)
        self.assertEqual([item['operation'] for item in change['steps']], ['exchange-carrier','mark-reader','verify-positions','check-seal'])
        self.assertEqual(change['steps'][2]['positions'],['seam','tear'])
        with self.assertRaisesRegex(ValueError,'new shift'):
            handover(unchanged,unchanged)
