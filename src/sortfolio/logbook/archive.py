"""Read-only unloading reports and saved reconciliation material."""
from collections import Counter
import json

from ..cards import digest
from ..labels import bounded, token


def route_sheet(log, shift, after=0, limit=50):
    cursor = bounded(after, 0, 2**63-1, 'receipt cursor')
    count = bounded(limit, 1, 256, 'receipt limit')
    with log.session() as connection:
        card = log.find(connection, shift)
        rows = connection.execute('SELECT seq,result FROM receipts WHERE shift=? AND seq>? ORDER BY seq LIMIT ?',
                                  (shift, cursor, count)).fetchall()
    results = [dict(json.loads(raw), sequence=seq) for seq, raw in rows]
    return {'shift': shift, 'stamp': card.wire()['fingerprint'], 'carts': results,
            'next': rows[-1][0] if rows else cursor}


def floor_report(log, shift):
    with log.session() as connection:
        card = log.find(connection, shift)
        receipts = connection.execute('SELECT cart FROM receipts WHERE shift=? ORDER BY seq', (shift,)).fetchall()
        summary = Counter()
        defects = Counter()
        for (cart,) in receipts:
            _, result = log.load_receipt(connection, shift, cart)
            summary[result['belt']] += 1
            if result.get('reason'):
                defects[result['reason']] += 1
    return {'shift': shift, 'clean': len(receipts), 'counts': dict(sorted(summary.items())),
            'exceptions': dict(sorted(defects.items())), 'card': card.print_spec()}


def snapshot(log, shift):
    token(shift, 'shift')
    with log.session() as cx:
        card = log.find(cx, shift)
        rows = cx.execute('SELECT seq,cart,source,result,fingerprint FROM receipts WHERE shift=? ORDER BY seq',
                          (shift,)).fetchall()
    records = []
    for seq, cart, source, result, stamp in rows:
        combined = {'source': json.loads(source), 'result': json.loads(result)}
        if digest(combined) != stamp:
            raise ValueError(f'snapshotted cart {cart} failed integrity')
        records.append(dict(combined, stamp=stamp, sequence=seq))
    output = {'card': card.wire(), 'records': records}
    return dict(output, stamp=digest(output))


def check_db(log):
    with log.session() as cx:
        flags = [row[0] for row in cx.execute('PRAGMA quick_check')]
        shifts = cx.execute('SELECT COUNT(*) FROM cards').fetchone()[0]
        receipts = cx.execute('SELECT COUNT(*) FROM receipts').fetchone()[0]
    return {'state': 'ready' if flags == ['ok'] else 'diagnostic', 'flags': flags,
            'shifts': shifts, 'receipts': receipts}


def compare_snapshots(previous, current):
    from ..cards import Seal
    from ..labels import array, field

    def collect(bundle):
        body = {key: field(bundle, key) for key in ('card', 'records')}
        if field(bundle, 'stamp') != digest(body):
            raise ValueError('invalid snapshot stamp')
        a_card = field(body['card'], 'shift')
        card = Seal.recover(a_card, body['card'])
        index = {}
        for row in array(body['records'], 16384, 'snapshot records'):
            data = {key: field(row, key) for key in ('source', 'result')}
            if digest(data) != field(row, 'stamp'):
                raise ValueError('invalid snapshot receipt')
            cart = field(data['source'], 'cart')
            route = field(data['result'], 'belt')
            if cart in index or data['result']['cart'] != cart or data['result']['shift'] != card.shift:
                raise ValueError('unexpected cart identity in snapshot')
            index[cart] = route
        return card.shift, index

    left, first = collect(previous)
    right, second = collect(current)
    advanced = [{'cart': name, 'previous': first[name], 'updated': second[name]}
                for name in sorted(first.keys() & second.keys()) if first[name] != second[name]]
    return {'from': left, 'to': right, 'added': sorted(second.keys() - first.keys()),
            'missing': sorted(first.keys() - second.keys()), 'changed': advanced}
