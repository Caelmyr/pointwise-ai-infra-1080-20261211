"""Documented workstation maintenance demo and bounded transport probes."""
from math import ceil
from random import Random
from time import perf_counter
import tracemalloc

from ..labels import bounded


def event(identity, label, tags, *, weight=1, state='train', generation='sales-floor'):
    return {'event': identity, 'generation': generation, 'label': label,
            'weight': weight, 'tags': tags, 'state': state}


def chunks(rows, width):
    return [{'key': f'desk-{index}', 'rows': rows[begin:begin+width]}
            for index, begin in enumerate(range(0, len(rows), width))]


def sample_fit():
    rows = [event('c01', 'hold', ['seam', 'tear'], weight=3),
            event('c02', 'release', [], weight=4), event('spare', None, [], weight=0, state='pad')]
    return {'shards': chunks(rows, 5), 'features': ['seam','tear'], 'generation': 'sales-floor'}


def demo(counter):
    product = sample_fit()
    fitted = counter.do('fit', product)
    first = {'shift': 'sales-morning', 'cart': 'new-001', 'mode': 'qr',
             'observed': ['seam','tear'], 'present': ['seam','tear']}
    second = dict(first, cart='new-002', present=[])
    witnesses = [dict(first, expected='hold'), dict(second, expected='release')]
    confirmed = counter.do('seal-reviewed', {'shift': first['shift'], 'mode': 'qr', 'model': fitted, 'witnesses': witnesses})
    if confirmed['state'] != 'sealed':
        raise RuntimeError('bench card did not meet the two independent demonstrations')
    # Different physical carts from the known reference examples.
    accepted = [counter.do('scan', dict(mark, cart=f'field-{idx}')) for idx, mark in enumerate((first, second), 1)]
    return {'confirmed': confirmed, 'receipt_plan': counter.do('plan-belts', {'receipts': accepted}),
            'route_report': counter.do('floor-report', {'shift': first['shift']})}


def _batch(amount):
    return [event(f'cart-{idx}', 'hold' if idx % 2 else 'release',
                  ['seam', 'tear'] if idx % 3 == 0 else [], weight=1 + idx % 5) for idx in range(amount)]


def bench(counter, size=247, repeat=5):
    size = bounded(size, 1, 4096, 'row count')
    repeat = bounded(repeat, 1, 100, 'repetitions')
    load = {'shards': chunks(_batch(size), 61), 'features': ['seam', 'tear'], 'generation': 'sales-floor'}
    times = []
    tracemalloc.start()
    try:
        for _ in range(repeat):
            opening = perf_counter()
            counter.do('fit', load)
            times.append(perf_counter() - opening)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    times.sort()
    return {'records': size, 'files': len(load['shards']), 'repeat': repeat, 'peak_bytes': peak,
            'p95_ms': times[ceil(repeat * .95) - 1] * 1000, 'rows_per_second': size*repeat/max(sum(times), 1e-12)}


def fuzz(counter, rounds=32, seed=1574):
    rounds = bounded(rounds, 1, 256, 'replay rounds')
    seed = bounded(seed, 0, 2**32-1, 'seed')
    rng = Random(seed)
    stable = refused = 0
    for _ in range(rounds):
        rows = _batch(rng.randrange(4, 35))
        original = counter.do('intake', {'shards': chunks(rows, 6)})
        rng.shuffle(rows)
        batches = chunks(rows, rng.randrange(3, 12))
        batches[0]['rows'].append(rows[-1])
        rng.shuffle(batches)
        change = counter.do('intake', {'shards': batches})
        if original['fingerprint'] != change['fingerprint']:
            raise RuntimeError('shipment identity changed after repartition')
        stable += 1
        different = dict(rows[-1], weight=rows[-1]['weight'] + 1)
        batches.append({'key': 'retransmit-conflict', 'rows': [different]})
        try:
            counter.do('intake', {'shards': batches})
        except ValueError:
            refused += 1
        else:
            raise RuntimeError('accepted a changed inspection under the original ID')
    return {'rounds': rounds, 'seed': seed, 'matched': stable, 'conflicts_rejected': refused}
