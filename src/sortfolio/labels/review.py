"""Trace changed inspections and confirm which items belong to a sampling roster."""
from .marks import array, field, token
from .shipments import Batch


def change_between(prior, ending):
    old = Batch.load(prior)
    new = Batch.load(ending)
    left = {row.event: row for row in old.events}
    right = {row.event: row for row in new.events}
    changed = []
    for key in sorted(left.keys() & right.keys()):
        former, updated = left[key].wire(), right[key].wire()
        touched = {item: [former[item], updated[item]] for item in former if former[item] != updated[item]}
        if touched:
            changed.append({'event': key, 'effects': touched})
    return {'added': sorted(right.keys() - left.keys()), 'withdrawn': sorted(left.keys() - right.keys()),
            'changed': changed, 'same_source': old.fingerprint == new.fingerprint}


def roster_match(shards, assignments):
    shipment = Batch.load(shards)
    expected = {}
    for instruction in array(assignments, 2048, 'sampling roster'):
        event = token(field(instruction, 'event'), 'event id')
        group = token(field(instruction, 'generation'), 'generation')
        if expected.setdefault(event, group) != group:
            raise ValueError(f'conflicting roster event {event}')
    seen = {row.event: row for row in shipment.events}
    ready, missed, disagreement = [], [], []
    for identity, group in sorted(expected.items()):
        row = seen.get(identity)
        if row is None:
            missed.append(identity)
        elif row.generation != group or row.state != 'train':
            disagreement.append({'event': identity, 'expected': group, 'actual': row.generation,
                                 'state': row.state})
        else:
            ready.append(identity)
    return {'ready': ready, 'missing': missed, 'disputed': disagreement,
            'additional': sorted(seen.keys() - expected.keys()), 'fingerprint': shipment.fingerprint}


def local_repairs(shards, requested, group):
    from .marks import indicator_set

    generation = token(group, 'target generation')
    known = indicator_set(requested)
    bundle = Batch.load(shards)
    rows = []
    for source in bundle.stations:
        unexpected = set()
        previous = set()
        empty = []
        for inspection in source.rows:
            if inspection.state != 'train':
                continue
            if inspection.generation != generation:
                previous.add(inspection.generation)
                continue
            unexpected.update(inspection.tags - known)
            if not inspection.tags:
                empty.append(inspection.event)
        rows.append({'station': source.key, 'other_generations': sorted(previous),
                     'unregistered': sorted(unexpected), 'clean_inspections': empty})
    return {'generation': generation, 'stations': rows, 'evidence': bundle.fingerprint}
