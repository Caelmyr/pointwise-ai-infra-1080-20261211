import unittest

from sortfolio.labels import Batch, Event, change_between, local_repairs, roster_match
from tests.fixtures import data, event


class TestLabels(unittest.TestCase):
    def test_repartition_digest_stable_even_with_cross_file_retries(self):
        a, b = event('a', 'hold', ['tear']), event('b', 'release', [])
        first = Batch.load(data(a, b)['shards'])
        files = [*data(b, key='east')['shards'], *data(a, b, a, key='north')['shards']]
        later = Batch.load(files + files[:1])
        self.assertEqual(later.fingerprint, first.fingerprint)
        self.assertEqual(later.summary()['cross_station_retries'], 1)
        self.assertEqual(later.summary()['replayed_files'], 1)
        self.assertEqual([row['duplicates'] for row in later.summary()['stations']], [0, 1])
        self.assertEqual(later.trace('b')['station_files'], ['east','north'])

    def test_conflict_at_same_identity_across_other_generation(self):
        original = event('old', 'release', [])
        moved = dict(original, generation='tomorrow')
        with self.assertRaisesRegex(ValueError, 'conflicting event old'):
            Batch.load(data(original)['shards'] + data(moved, key='upstairs')['shards'])

    def test_conflicting_shard_key_reuse_is_rejected(self):
        first = data(event('a', 'hold', []))['shards']
        second = data(event('b', 'hold', []))['shards']
        with self.assertRaisesRegex(ValueError, 'conflicting station file'):
            Batch.load(first + second)

    def test_repeated_indicators_do_not_add_presence(self):
        parsed = Event.unpack(event('a', 'hold', ['tear', 'tear', 'seam']))
        self.assertEqual(parsed.tags, {'seam','tear'})
        self.assertEqual(parsed.wire()['tags'], ['seam','tear'])

    def test_invalid_evidence_and_valid_padding_distinguished(self):
        row = event('a', 'hold', ['tear'])
        for altered in ({'weight': 0}, {'weight': True}, {'event':'cart/a'}, {'label':None}, {'state':'wrong'}):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                Event.unpack(dict(row, **altered))
        self.assertEqual(Event.unpack(event('gap', None, [], weight=0, state='pad')).weight, 0)

    def test_changed_observations_distinguished_from_redelivery(self):
        a, b = event('a','hold',[]), event('b','hold',[])
        base = data(a,b)['shards']
        later = data(dict(a, tags=['seam']), event('c','release',[]))['shards']
        report = change_between(base,later)
        self.assertEqual(report['changed'], [{'event':'a','effects':{'tags':[[],['seam']]}}])
        self.assertEqual(report['withdrawn'], ['b'])
        self.assertEqual(report['added'], ['c'])
        self.assertTrue(change_between(base,data(b,a,key='new')['shards'])['same_source'])

    def test_sampling_roster_matches_only_appropriate_generation(self):
        good = event('due','hold',['seam'])
        bad = event('future','release',[],generation='other')
        pending = [{'event': key, 'generation':'sales-floor'} for key in ('due','future','missing')]
        sorted_out = roster_match(data(good,bad,event('extra','release',[]))['shards'], pending)
        self.assertEqual(sorted_out['ready'], ['due'])
        self.assertEqual(sorted_out['missing'], ['missing'])
        self.assertEqual(sorted_out['disputed'][0]['actual'], 'other')
        self.assertEqual(sorted_out['additional'], ['extra'])

    def test_repair_view_keeps_noise_separate_from_clean_negative(self):
        old = event('old','release',[],generation='other')
        uncovered = event('unknown','hold',['unlisted'])
        missing = event('none','release',[])
        report = local_repairs(data(old,uncovered,missing)['shards'], ['seam'], 'sales-floor')
        self.assertEqual(report['stations'][0]['clean_inspections'], ['none'])
        self.assertEqual(report['stations'][0]['unregistered'], ['unlisted'])
        self.assertEqual(report['stations'][0]['other_generations'], ['other'])
