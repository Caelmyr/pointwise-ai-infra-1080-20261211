"""Recorder-local diagnostics for incomplete supervision and label drift."""
from collections import Counter
from fractions import Fraction

from ..labels import CLASSES, array, bounded, field, token
from .forensics import scope
from .learn import Tally, register_input


def sensitivity(body):
    station, features, generation = scope(body)
    baseline = Tally.on(station.rows, features, generation)
    label = token(field(body, 'label'), 'class label')
    if label not in CLASSES:
        raise ValueError('unknown training outcome')
    tags = sorted(features)
    prior_mass = baseline.class_mass[label]
    reductions = []
    for row in station.rows:
        if row.state != 'train' or row.generation != generation or row.label != label:
            continue
        mass_without = prior_mass - row.weight
        different = {}
        for tag in tags:
            previous = baseline.rate(label, tag)
            support = baseline.positives[label][tag] - (row.weight if tag in row.tags else 0)
            candidate = Fraction(support + 1, mass_without + 2)
            if candidate != previous:
                different[tag] = str(candidate - previous)
        reductions.append({'event': row.event, 'remaining_weight': mass_without, 'rate_delta': different})
    return {'station': station.key, 'generation': generation, 'class_mass': prior_mass, 'removal': reductions}


def acceptance(body):
    batch, features, generation = register_input(body)
    conditions = field(body, 'requirements')
    minimum = bounded(field(conditions, 'minimum_observations'), 1, 16384, 'minimum inspection events')
    required = [token(tag, 'required indicator') for tag in array(field(conditions, 'required'), 32, 'required indicators')]
    if len(required) != len(set(required)) or not set(required) <= features:
        raise ValueError('invalid required indicators')
    report = []
    for source in batch.stations:
        used = [event for event in source.rows if event.generation == generation and event.state == 'train']
        by_class = Counter(event.label for event in used)
        counts = Counter(tag for event in used for tag in event.tags)
        absent = [tag for tag in required if not counts[tag]]
        small = [label for label in CLASSES if by_class[label] < minimum]
        report.append({'station': source.key, 'class_count': dict(by_class), 'missing_indicators': absent,
                       'undersupported': small, 'eligible': not (absent or small)})
    return {'generation': generation, 'stations': report, 'eligible': [row['station'] for row in report if row['eligible']]}


def measure_coverage(body):
    """Count co-occurrences of recognized signals for independent scanner maintenance."""
    from itertools import combinations

    station, features, generation = scope(body)
    visible = sorted(features)
    pairs = tuple(combinations(visible, 2))
    reports = {}
    for label in CLASSES:
        amounts = dict.fromkeys(pairs, 0)
        none = all_hits = seen = 0
        for event in station.rows:
            if event.label != label or event.state != 'train' or event.generation != generation:
                continue
            observed = event.tags & features
            seen += event.weight
            if not observed:
                none += event.weight
            if observed == features:
                all_hits += event.weight
            for pair in combinations(sorted(observed), 2):
                amounts[pair] += event.weight
        reports[label] = {'any': seen - none, 'full': all_hits, 'weight': seen,
                          'pairs': [{'first': a, 'second': b, 'weight': amounts[a,b]} for a,b in pairs]}
    return {'station': station.key, 'generation': generation, 'class_coverage': reports}
