import unittest

from sortfolio.signals import (calibration_exceptions, change_one, delta_witness, infer,
                               observed_disagreement, odds_limits, qualify, score_bins)
from tests.fixtures import model, ticket, witness


class TestSignals(unittest.TestCase):
    def test_complete_case_uses_negative_and_positive_likelihood(self):
        fitted = infer(model(),ticket(present=['tear']))
        self.assertEqual(fitted['odds'],'8/3')
        self.assertEqual(fitted['action'],'hold')
        self.assertEqual(fitted['factors'],[{'tag':'seam','present':False,'factor':'2/3'},
                                            {'tag':'tear','present':True,'factor':'4'}])

    def test_unobserved_signals_expand_the_diagnostic_bound(self):
        sample = dict(ticket(mode='paper'),model=model())
        bands = odds_limits(sample)
        self.assertEqual(bands['observed_odds'],'2/3')
        self.assertEqual(bands['min_if_completed'],'1/6')
        self.assertEqual(bands['max_if_completed'],'8/3')
        self.assertEqual(bands['bound_routes'],['release','hold'])

    def test_unsupported_feature_rejected_and_exact_thresholds(self):
        with self.assertRaisesRegex(ValueError,'invalid checked indicators'):
            infer(model(),dict(ticket(),present=['missing']))
        partial = ticket(mode='paper',present=['seam'])
        self.assertEqual(infer(model(),partial,include_unchecked=False)['action'],'review')
        self.assertEqual(infer(model(),ticket(mode='paper'),include_unchecked=False)['odds'],'2/3')

    def test_independent_witnesses_require_all_codes_and_distinct_ids(self):
        accepted = witness('upstairs','hold',['tear'])
        self.assertEqual(qualify(model(),[accepted,accepted])['weight'],1)
        self.assertEqual(qualify(model(),[])['state'],'unverified')
        with self.assertRaisesRegex(ValueError,'all indicators'):
            qualify(model(),[dict(accepted,observed=['tear'])])
        with self.assertRaisesRegex(ValueError,'conflicts'):
            qualify(model(),[accepted,dict(accepted,weight=3)])

    def test_weighted_misroutes_are_qualified_by_actual_outcome(self):
        observations = [witness('g','hold',['tear'],3),witness('b','hold',[],4)]
        result = qualify(model(),observations)
        self.assertEqual((result['error_weight'],result['weight'],result['loss']), (4,7,'4/7'))
        self.assertEqual(result['state'],'rejected')
        another = model('next')
        another['conditional']['hold']['tear'] = '1/2'
        difference = delta_witness(model(),another,observations)
        self.assertEqual(difference['changes'][1]['route_after'],'review')

    def test_witness_score_bins_keep_threshold_mass_in_exact_upper_bucket(self):
        cases = [witness('one','release',[],4),witness('two','hold',['tear'],1)]
        split = score_bins(model(),cases,['1/6','8/3'])
        self.assertEqual([bin['mass'] for bin in split['score_ranges']],[0,4,1])
        self.assertEqual(split['witness_routes'],{'hold':1,'release':4,'review':0})
        with self.assertRaisesRegex(ValueError,'increasing'):
            score_bins(model(),cases,['2','2/1'])

    def test_station_exception_report_does_not_claim_unverified_sites(self):
        cells = [{'station':'up','witnesses':[witness('a','release')]}, {'station':'down','witnesses':[]}]
        result = calibration_exceptions(model(),cells)
        self.assertEqual(result['cleared'],['up'])
        self.assertEqual(result['stations'][0]['state'],'unverified')

    def test_complete_readback_independently_detects_unsafe_belt(self):
        request = {'model':model(),'scans':[dict(ticket(present=['tear']),odds_readback='1/3')]}
        result = observed_disagreement(request)['results'][0]
        self.assertEqual(result['difference'],'-7/3')
        self.assertEqual(result['reader_route'],'release')
        self.assertEqual(result['reference_route'],'hold')

    def test_flip_list_reports_actual_destination_change(self):
        start = change_one(dict(ticket(present=['tear']),model=model()))
        self.assertEqual(start['before']['odds'],'8/3')
        self.assertEqual(start['bits'][0]['route'],'hold')
        self.assertFalse(start['bits'][0]['moves'])
        self.assertEqual(start['bits'][1]['odds'],'1/6')
        self.assertTrue(start['bits'][1]['moves'])
