"""Prepare diagnostic cards for an instructor and compare checked releases."""
from ..labels import array, field, token
from .binary import digest
from .press import Seal


def compare(left, right):
    before, after = Seal.load(left), Seal.load(right)
    original = set(before.observes)
    current = set(after.observes)
    changed = {}
    for label in before.model.conditional:
        a = before.model.conditional[label]
        b = after.model.conditional[label]
        changed[label] = {tag: str(b[tag] - a[tag]) for tag in sorted(a.keys() & b.keys()) if a[tag] != b[tag]}
    return {'previous': before.print_spec(), 'latest': after.print_spec(),
            'new_indicators': sorted(current - original), 'lost_indicators': sorted(original-current),
            'changes': changed, 'same_training_generation': before.model.generation == after.model.generation}


def crates(cards):
    contents = {}
    for source in array(cards, 96, 'card shipment'):
        card = Seal.load(source)
        record = card.wire()
        if contents.setdefault(card.shift, record) != record:
            raise ValueError(f'conflicting cards for shift {card.shift}')
    sorted_cards = [contents[key] for key in sorted(contents)]
    shipment = {'encoding': 'offline-reader-cards', 'contents': sorted_cards}
    return dict(shipment, stamp=digest(shipment))


def unpack(shipping, shift):
    key = token(shift, 'shift')
    payload = field(shipping, 'contents')
    canonical = crates(payload)
    if canonical != shipping:
        raise ValueError('shipping stamp mismatch')
    for card in payload:
        if card['shift'] == key:
            return Seal.recover(key, card).wire()
    raise ValueError('no card for chosen shift')


def portable_size(card):
    """Measure the canonical carrier image the offline station would store."""
    import json

    unpacked = Seal.load(card)
    entries = {label: len(json.dumps(cells, sort_keys=True, separators=(',', ':')))
               for label, cells in unpacked.model.wire()['conditional'].items()}
    return {'bytes': len(json.dumps(unpacked.wire(), separators=(',', ':'), sort_keys=True)),
            'conditionals': entries, 'features': len(unpacked.model.features), 'card': unpacked.print_spec()}


def available_cards(releases, ceiling):
    from ..labels import bounded

    maximum = bounded(ceiling, 1, 2**30, 'card byte budget')
    reports = []
    for item in array(releases, 96, 'planned cards'):
        detail = portable_size(item)
        reports.append(dict(detail, state='storable' if detail['bytes'] <= maximum else 'exceeds-reader-budget'))
    return {'capacity': maximum, 'cards': reports}


def handover(current, replacement):
    """Prepare the carriage-change instructions used across shift boundaries."""
    previous = Seal.load(current)
    upcoming = Seal.load(replacement)
    if previous.shift == upcoming.shift:
        raise ValueError('replacement requires a new shift')
    old = previous.print_spec()
    new = upcoming.print_spec()
    flips = {'reader_changed': old['reader'] != new['reader'], 'header_changed': old['header'] != new['header'],
             'positions_changed': old['positions'] != new['positions']}
    operations = []
    if flips['header_changed']:
        operations.append({'operation': 'exchange-carrier', 'from': old['header'], 'to': new['header']})
    if flips['reader_changed']:
        operations.append({'operation': 'mark-reader', 'mark': new['reader']})
    if flips['positions_changed']:
        operations.append({'operation': 'verify-positions', 'positions': new['positions']})
    operations.append({'operation': 'check-seal', 'stamp': new['fingerprint']})
    return {'old_shift': previous.shift, 'new_shift': upcoming.shift, 'steps': operations,
            'previous': old, 'replacement': new}
