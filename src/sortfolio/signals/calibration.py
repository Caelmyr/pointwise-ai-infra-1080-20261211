"""Replay a fully checked independent set of signed merchandise observations."""
from fractions import Fraction

from ..cards import Model
from ..labels import array, bounded, field, token
from .score import Signs, infer


def qualify(model, cases):
    model = model if isinstance(model, Model) else Model.load(model)
    observed = {}
    for line in array(cases, 256, 'calibration cases'):
        identity = token(field(line, 'cart'), 'witness cart')
        signs = Signs.load(line, model.features)
        if signs.observed != set(model.features):
            raise ValueError('calibration cart requires all indicators')
        decision = field(line, 'expected')
        if decision not in ('hold', 'release', 'review'):
            raise ValueError('invalid witnessed decision')
        weight = bounded(line.get('weight', 1), 1, 10**6, 'witness weight')
        lookup = (signs, decision, weight)
        if observed.setdefault(identity, lookup) != lookup:
            raise ValueError(f'witness {identity} conflicts')
    missed = 0
    stores = []
    for identity, (signs, expected, weight) in sorted(observed.items()):
        predicted = infer(model, signs.wire())
        if expected != predicted['action']:
            missed += weight
        stores.append({'cart': identity, 'expected': expected, 'actual': predicted['action'],
                       'odds': predicted['odds'], 'weight': weight})
    total = sum(item['weight'] for item in stores)
    return {'state': 'unverified' if not stores else 'rejected' if missed else 'approved', 'witnesses': stores,
            'error_weight': missed, 'weight': total, 'loss': str(Fraction(missed, total)) if total else None}


def delta_witness(first, second, witnesses):
    a = qualify(first, witnesses)
    b = qualify(second, witnesses)
    changes = []
    for former, current in zip(a['witnesses'], b['witnesses'], strict=True):
        difference = Fraction(current['odds']) - Fraction(former['odds'])
        if difference:
            changes.append({'cart': former['cart'], 'odds_delta': str(difference),
                            'route_before': former['actual'], 'route_after': current['actual']})
    return {'loss_before': a['loss'], 'loss_after': b['loss'], 'changes': changes}


def score_bins(model, cases, boundaries):
    """Count witness weight on each side of reader confidence cutoffs."""
    from bisect import bisect_right
    from ..cards import fraction

    cuts = [fraction(edge, 'odds cutoff') for edge in array(boundaries, 32, 'odds cutoffs')]
    if sorted(set(cuts)) != cuts or any(edge <= 0 for edge in cuts):
        raise ValueError('odds cutoffs must be positive and increasing')
    fit = qualify(model, cases)
    counters = [{'mass': 0, 'misrouted': 0, 'cart_count': 0} for _ in range(len(cuts)+1)]
    routes = {'hold': 0, 'release': 0, 'review': 0}
    for row in fit['witnesses']:
        index = bisect_right(cuts, Fraction(row['odds']))
        counters[index]['cart_count'] += 1
        counters[index]['mass'] += row['weight']
        if row['actual'] != row['expected']:
            counters[index]['misrouted'] += row['weight']
        routes[row['actual']] += row['weight']
    edges = ['0', *map(str, cuts), None]
    return {'score_ranges': [dict(row, bounds=edges[index:index+2]) for index, row in enumerate(counters)],
            'witness_routes': routes, 'state': fit['state']}


def calibration_exceptions(model, snapshots):
    """Return only failed cart witnesses, preserving their declared station."""
    station_reports = []
    checked = set()
    for record in array(snapshots, 64, 'station checks'):
        name = token(field(record, 'station'), 'witness station')
        if name in checked:
            raise ValueError(f'repeated witness station {name}')
        checked.add(name)
        report = qualify(model, field(record, 'witnesses'))
        issues = [item for item in report['witnesses'] if item['actual'] != item['expected']]
        station_reports.append({'station': name, 'state': report['state'], 'issue_weight': report['error_weight'],
                                'failed_carts': issues})
    stations = sorted(station_reports, key=lambda record: record['station'])
    return {'stations': stations, 'cleared': [record['station'] for record in stations if record['state'] == 'approved']}
