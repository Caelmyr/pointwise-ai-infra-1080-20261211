"""Coordinate an offline shift's fitting, engraved cards and receipt operations."""
from ..cards import Seal, available_cards, compare, crates, handover, portable_size, unpack
from ..docks import Ticket, destination_plan, pallet, plan_opening, preview_tray, reconcile, scanner_repair, sort_cart, transfer_round, unload
from ..labels import Batch, change_between, local_repairs, roster_match
from ..likelihood import acceptance, compare_fits, fit, heldout_counts, measure_coverage, sensitivity, station_statistics
from ..logbook import check_db, compare_snapshots, floor_report, route_sheet, snapshot
from ..signals import calibration_exceptions, change_one, delta_witness, observed_disagreement, odds_limits, qualify, score_bins


class Counter:
    def __init__(self, store):
        self.store = store

    def do(self, action, body):
        if not isinstance(body, dict):
            raise ValueError('expected an operation object')
        if action in STATIC:
            return STATIC[action](body)
        elif action in REGISTER:
            return REGISTER[action](self.store, body)
        raise ValueError('unknown action')


def checked_card(store, body):
    card = Seal.load(body)
    confirmed = qualify(card.model, body['witnesses'])
    if confirmed['state'] != 'approved':
        return {'state': 'blocked', 'review': confirmed}
    sealed = store.seal(card)
    return {'state': 'sealed', 'card': sealed, 'review': confirmed}


STATIC = {
    'fit': fit,
    'station-coverage': measure_coverage,
    'scanner-check': observed_disagreement,
    'flip-checklist': change_one,
    'change-cassette': lambda body: handover(body['current'], body['replacement']),
    'ship-pallet': lambda body: pallet(body['receipts'], body['destination']),
    'unload': lambda body: unload(body['manifest'], body['confirmed']),
    'sampling-acceptance': acceptance,
    'station-sensitivity': sensitivity,
    'intake-repairs': lambda body: local_repairs(body['shards'], body['features'], body['generation']),
    'card-size': portable_size,
    'reader-capacity': lambda body: available_cards(body['cards'], body['bytes']),
    'witness-bins': lambda body: score_bins(body['model'], body['witnesses'], body['odds_cutoffs']),
    'witness-exceptions': lambda body: calibration_exceptions(body['model'], body['stations']),
    'transfer-wave': lambda body: transfer_round(body['receipts'], body['capacity']),
    'recover-belt-count': lambda body: scanner_repair(body['expected'], body['batches']),
    'compare-snapshots': lambda body: compare_snapshots(body['previous'], body['current']),
    'station-statistics': station_statistics,
    'station-delta': lambda body: compare_fits(body['previous'], body['current']),
    'holdout-counts': heldout_counts,
    'intake': lambda body: Batch.load(body['shards']).summary(),
    'intake-trace': lambda body: Batch.load(body['shards']).trace(body['event']),
    'generations': lambda body: Batch.load(body['shards']).inventory(),
    'intake-diff': lambda body: change_between(body['previous'], body['current']),
    'roster-match': lambda body: roster_match(body['shards'], body['queue']),
    'card-diff': lambda body: compare(body['previous'], body['current']),
    'pack-cards': lambda body: crates(body['cards']),
    'unpack-card': lambda body: unpack(body['shipment'], body['shift']),
    'inspect-witnesses': lambda body: qualify(body['model'], body['witnesses']),
    'witness-changes': lambda body: delta_witness(body['previous'], body['current'], body['witnesses']),
    'evidence-bounds': odds_limits,
    'reconcile-belts': lambda body: reconcile(body['expected'], body['observed']),
    'plan-belts': lambda body: destination_plan(body['receipts']),
    'plan-opening': lambda body: plan_opening(body).preview(),
}
REGISTER = {
    'seal': lambda store, body: store.seal(Seal.load(body)),
    'seal-reviewed': checked_card,
    'open-shift': lambda store, body: store.open_shift(plan_opening(body)),
    'shift-opening': lambda store, body: store.read_opening(body['shift']),
    'card': lambda store, body: store.card(body['shift']).wire(),
    'reader-plan': lambda store, body: store.card(body['shift']).print_spec(),
    'scan': lambda store, body: store.route(Ticket.load(body), sort_cart),
    'preview-tray': lambda store, body: {'receipts': preview_tray(store.card(body['shift']), body['tickets'])},
    'read': lambda store, body: store.read(body['shift'], body['cart']),
    'receipts': lambda store, body: route_sheet(store, body['shift'], body.get('after', 0), body.get('limit', 50)),
    'floor-report': lambda store, body: floor_report(store, body['shift']),
    'snapshot': lambda store, body: snapshot(store, body['shift']),
    'check-db': lambda store, body: check_db(store),
}
ACTIONS = tuple(sorted(STATIC.keys() | REGISTER.keys()))
