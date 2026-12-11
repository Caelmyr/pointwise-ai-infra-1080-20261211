from fractions import Fraction
import unittest

from sortfolio.likelihood import acceptance, compare_fits, heldout_counts, learn, measure_coverage, sensitivity, station_statistics
from tests.fixtures import data, event


class TestLikelihood(unittest.TestCase):
    def test_single_station_add_one_in_exact_arithmetic(self):
        case = data(event('x','release',[]),event('y','hold',['seam','tear'],weight=3))
        result = learn(case)
        self.assertEqual(result['class_mass'], {'hold':3,'release':1})
        self.assertEqual(result['conditional']['hold'], {'seam':'4/5','tear':'4/5'})
        self.assertEqual(result['conditional']['release'], {'seam':'1/3','tear':'1/3'})

    def test_all_padding_leaves_smoothed_model_finite(self):
        payload = data(event('padding', None, [], weight=0, state='pad'))
        fit = learn(payload)
        self.assertEqual({'hold': 0, 'release': 0}, fit['class_mass'])
        self.assertEqual({label: {'seam': '1/2', 'tear': '1/2'} for label in ('hold', 'release')},
                         fit['conditional'])

    def test_weight_is_not_duplicated_by_repeated_bits_or_retry(self):
        repeated = event('case','hold',['seam','seam'],weight=17)
        report = station_statistics(data(repeated,repeated))['stations'][0]
        self.assertEqual(report['weights']['hold'], 17)
        self.assertEqual(report['present']['hold']['seam'], 17)
        self.assertEqual(report['observations'], 1)

    def test_masked_heldout_and_later_records_do_not_join_current_fit(self):
        examples = [event('now','hold',['seam']),event('pad',None,['tear'],state='pad',weight=0),
                    event('future','hold',['tear'],generation='next'),event('ref','release',['tear'],state='witness')]
        report = station_statistics(data(*examples))['stations'][0]
        self.assertEqual(report['observations'], 1)
        self.assertEqual(report['present'], {'hold':{'seam':1,'tear':0},'release':{'seam':0,'tear':0}})
        self.assertEqual(report['smoothed']['release'], {'seam':'1/2','tear':'1/2'})

    def test_large_mass_keeps_small_probability_denominator(self):
        rows = [event('a','release',[],weight=10**9), event('b','release',['seam'])]
        value = learn(data(*rows))['conditional']['release']['seam']
        self.assertEqual(Fraction(value), Fraction(2,10**9+3))

    def test_witness_count_reports_absent_class_as_unknown(self):
        focus = event('held','hold',['seam'],weight=5,state='witness')
        report = heldout_counts(data(focus,event('train','release',['seam'])))
        self.assertEqual(report['holdout_events'], 1)
        self.assertEqual(report['features'][0]['evidence']['hold']['ratio'], '1')
        self.assertIsNone(report['features'][0]['evidence']['release']['ratio'])

    def test_drift_keeps_actual_changes_by_class(self):
        previous = data(event('one','hold',[]))
        current = data(event('one','hold',['tear']))
        outcome = compare_fits(previous,current)
        self.assertEqual(outcome['differences'], [{'label':'hold','tag':'tear','shift':'1/3','present_before':0,'present_after':1}])

    def test_sensitivity_resets_empty_class_and_feature_deltas(self):
        payload = dict(data(event('case','release',['seam'],weight=4)),label='release')
        witness = sensitivity(payload)['removal'][0]
        self.assertEqual(witness['remaining_weight'], 0)
        self.assertEqual(witness['rate_delta'], {'seam':'-1/3', 'tear':'1/3'})

    def test_collocated_signal_measurements_only_count_matching_class(self):
        payload = data(event('pair','release',['seam','tear'],weight=4),event('only','release',['seam']),event('clear','hold',[]))
        result = measure_coverage(payload)['class_coverage']
        self.assertEqual(result['release']['pairs'][0]['weight'],4)
        self.assertEqual(result['release']['full'],4)
        self.assertEqual(result['release']['any'],5)
        self.assertEqual(result['hold']['any'],0)

    def test_sampling_approval_requires_distinct_real_inspections(self):
        row = event('again','release',['seam'],weight=15)
        request = dict(data(row,row),requirements={'minimum_observations':2,'required':['seam','tear']})
        rejected = acceptance(request)['stations'][0]
        self.assertEqual(rejected['class_count'], {'release':1})
        self.assertEqual(rejected['missing_indicators'], ['tear'])
        self.assertEqual(rejected['undersupported'], ['hold','release'])
