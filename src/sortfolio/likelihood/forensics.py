"""Diagnose which scanner-local conditionals changed during maintenance."""
from fractions import Fraction

from ..labels import CLASSES, field, token
from .learn import Tally, register_input


def scope(body):
    batch, features, generation = register_input(body)
    stations = {station.key: station for station in batch.stations}
    key = token(field(body, 'station'), 'station key')
    if key not in stations:
        raise ValueError('unknown station file')
    return stations[key], features, generation


def compare_fits(before, after):
    left, features, previous_generation = scope(before)
    right, later_features, later_generation = scope(after)
    if features != later_features:
        raise ValueError('fit comparison needs the same indicator list')
    previous = Tally.on(left.rows, features, previous_generation)
    later = Tally.on(right.rows, features, later_generation)
    moved = []
    for label in CLASSES:
        for tag in sorted(features):
            gap = later.rate(label, tag) - previous.rate(label, tag)
            if gap:
                moved.append({'label': label, 'tag': tag, 'shift': str(gap),
                              'present_before': previous.positives[label][tag], 'present_after': later.positives[label][tag]})
    return {'old': previous.summary(), 'new': later.summary(), 'differences': moved}


def heldout_counts(body):
    station, features, generation = scope(body)
    heldout = [event for event in station.rows if event.state == 'witness' and event.generation == generation]
    output = []
    for tag in sorted(features):
        by_label = {}
        for label in CLASSES:
            rows = [event for event in heldout if event.label == label]
            mass = sum(row.weight for row in rows)
            seen = sum(row.weight for row in rows if tag in row.tags)
            by_label[label] = {'examined': mass, 'positive': seen,
                               'ratio': str(Fraction(seen, mass)) if mass else None}
        output.append({'feature': tag, 'evidence': by_label})
    return {'station': station.key, 'generation': generation, 'holdout_events': len(heldout), 'features': output}
