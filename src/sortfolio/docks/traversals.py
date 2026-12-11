"""Compare a decoded receipt sheet with a physical workcell's belt readings."""
from collections import Counter

from ..cards import digest
from ..labels import array, field, token
from .tickets import BELTS


def reconcile(expected, observed):
    issued = {}
    received = {}
    for entry in array(expected, 256, 'issued cart receipts'):
        identity = token(field(entry, 'cart'), 'cart')
        belt = field(entry, 'belt')
        if belt not in BELTS.values():
            raise ValueError('unknown issued belt')
        if issued.setdefault(identity, belt) != belt:
            raise ValueError(f'conflicting issued routes for {identity}')
    for scan in array(observed, 256, 'belt readings'):
        identity = token(field(scan, 'cart'), 'cart')
        belt = field(scan, 'belt')
        if belt not in BELTS.values():
            raise ValueError('unknown observed belt')
        received.setdefault(identity, set()).add(belt)
    misplaced = []
    matches = Counter()
    for key in sorted(issued.keys() & received.keys()):
        movement = received[key]
        if movement == {issued[key]}:
            matches[issued[key]] += 1
        else:
            misplaced.append({'cart': key, 'expected': issued[key], 'observed': sorted(movement)})
    missing = sorted(issued.keys() - received.keys())
    unexpected = sorted(received.keys() - issued.keys())
    content = {'matched': dict(sorted(matches.items())), 'misplaced': misplaced,
               'missing': missing, 'unlisted': unexpected, 'clean': not (misplaced or missing or unexpected)}
    return dict(content, stamp=digest(content))


def destination_plan(receipts):
    belts = {lane: [] for lane in sorted(BELTS.values())}
    identities = set()
    for receipt in array(receipts, 256, 'destination receipts'):
        key = token(field(receipt, 'cart'), 'cart')
        if key in identities:
            raise ValueError(f'repeated cart {key} in destination plan')
        identities.add(key)
        candidate = field(receipt, 'belt')
        if candidate not in belts:
            raise ValueError('unknown destination belt')
        belts[candidate].append(key)
    return {'loads': [{'belt': key, 'carts': value} for key, value in belts.items()],
            'count': len(identities)}


def transfer_round(receipts, capacity):
    """Organize existing receipts into one loading wave per physical belt capacity."""
    from ..labels import bounded

    plans = destination_plan(receipts)['loads']
    stores = []
    held = []
    for lane in plans:
        key = lane['belt']
        slots = bounded(field(capacity, key), 0, 256, 'belt capacity')
        carts = lane['carts']
        loading = carts[:slots]
        waiting = carts[slots:]
        if loading:
            stores.append({'belt': key, 'qty': len(loading), 'cart_ids': loading})
        if waiting:
            held.extend({'cart': identity, 'belt': key, 'reason': 'belt-full'} for identity in waiting)
    return {'loaded': stores, 'waiting': held, 'total': sum(lane['qty'] for lane in stores)}


def scanner_repair(expected, batches):
    """Confirm recovered scanner reports before closing a belt count."""
    scanned = {}
    retry_count = 0
    for group in array(batches, 96, 'scanner readings'):
        identity = token(field(group, 'reader'), 'reader')
        seen = array(field(group, 'observed'), 256, 'belt reports')
        canonical = { (token(field(row, 'cart'), 'cart'), field(row, 'belt')) for row in seen }
        if any(belt not in BELTS.values() for _, belt in canonical):
            raise ValueError('unknown belt in scanner readings')
        former = scanned.get(identity)
        if former is not None:
            if former != canonical:
                raise ValueError(f'reader {identity} supplied conflicting reports')
            retry_count += 1
        else:
            scanned[identity] = canonical
    observed = [{'cart': identity, 'belt': belt} for identity, belt in sorted(set().union(*scanned.values()))]
    output = reconcile(expected, observed)
    output.update(readers=sorted(scanned), repeated_readers=retry_count)
    return output
