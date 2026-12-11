"""Bind a physical cart handoff to its originating receipt and count transitions."""
from ..cards import digest
from ..labels import array, field, token
from .tickets import BELTS


def pallet(receipts, destination):
    final = token(destination, 'destination belt')
    if final not in BELTS.values():
        raise ValueError('unknown destination')
    sealed = {}
    shift = None
    for source in array(receipts, 256, 'pallet receipts'):
        piece = token(field(source, 'cart'), 'cart')
        current = token(field(source, 'shift'), 'shift')
        if shift is None:
            shift = current
        if current != shift or field(source, 'belt') != final:
            raise ValueError('receipt for different pallet destination')
        stamp = token(field(source, 'card_fingerprint'), 'seal fingerprint')
        if not isinstance(stamp, str) or len(stamp) != 64:
            raise ValueError('receipt has no card stamp')
        if piece in sealed and sealed[piece] != stamp:
            raise ValueError('duplicate cart under different card stamp')
        sealed[piece] = stamp
    if not sealed:
        raise ValueError('cannot ship an empty pallet')
    if len(set(sealed.values())) > 1:
        raise ValueError('cannot mix card stamps on a pallet')
    manifest = {'shift': shift, 'belt': final, 'items': sorted(sealed), 'card_fingerprint': next(iter(sealed.values()))}
    return dict(manifest, manifest_id=digest(manifest))


def unload(manifest, confirmed):
    payload = {key: field(manifest, key) for key in ('shift','belt','items','card_fingerprint')}
    if digest(payload) != field(manifest, 'manifest_id'):
        raise ValueError('damaged pallet manifest')
    expected = {token(item, 'listed cart') for item in array(payload['items'], 256, 'cart list')}
    readings = [token(item, 'observed cart') for item in array(confirmed, 256, 'unloaded carts')]
    received = set(readings)
    missing = sorted(expected - received)
    unexpected = sorted(received - expected)
    return {'received': sorted(expected & received), 'missing': missing, 'unexpected': unexpected,
            'duplicate_scans': len(readings)-len(received), 'closed': not (missing or unexpected),
            'manifest_id': manifest['manifest_id']}
