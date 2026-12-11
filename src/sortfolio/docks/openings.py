"""Programmatic shift opening: replay an independent QC sheet, choose a carrier.

The caller supplies the shift id, the fitted training model, a fully checked
quality-control sheet and the tickets actually waiting at shift start.  The
station itself decides which single carrier (paper seam reader or full QR
reader) is installed: it scores every waiting ticket under both candidate
cards, maximises the number of tickets that can leave automatically, and
breaks ties toward the fuller QR evidence.  The selection basis is recorded
so a later shift can explain exactly which floor actions were preserved.
"""
from dataclasses import dataclass

from ..cards import Seal
from ..labels import array, field, indicator_set, token
from ..signals import qualify
from .tickets import Ticket, sort_cart

CARRIERS = ('paper', 'qr')


def _pending_ticket(shift, body):
    # Pending tickets describe a physical carrier and the checks already made;
    # the shift is attached by the opening request rather than each line.
    try:
        cart = token(field(body, 'cart'), 'cart')
        mode = body['mode']
        if mode not in CARRIERS:
            raise ValueError('unknown ticket carrier')
        observed = indicator_set(field(body, 'observed'))
        present = indicator_set(field(body, 'present'))
    except ValueError as exc:
        raise ValueError(f'pending cart {body.get("cart", "?")}: {exc}') from exc
    if not present <= observed:
        raise ValueError(f'pending cart {cart}: positive indicator has no observation')
    if mode == 'paper' and observed != {'seam'}:
        raise ValueError(f'pending cart {cart}: paper ticket needs exactly the seam check')
    return Ticket(shift, cart, mode, present, observed)


def _project(card, tickets):
    automatic, manual = [], []
    for ticket in tickets:
        receipt = sort_cart(card, ticket)
        bucket = manual if receipt.get('reason') == 'carrier-unavailable' else automatic
        bucket.append({'cart': ticket.cart, 'mode': ticket.mode, 'action': receipt['action'],
                       'belt': receipt['belt'], 'reason': receipt.get('reason'),
                       'odds': receipt.get('odds'), 'factors': receipt.get('factors')})
    return automatic, manual


def plan_opening(request):
    shift = token(field(request, 'shift'), 'shift')
    model = field(request, 'model')
    witnesses = array(field(request, 'quality'), 256, 'quality control sheet')
    pending_sources = array(field(request, 'pending'), 4096, 'pending tickets')
    pending = [_pending_ticket(shift, source) for source in pending_sources]
    identities = [ticket.cart for ticket in pending]
    if len(set(identities)) != len(identities):
        raise ValueError('pending tickets contain a repeated cart')

    # Independent replay: the QC sheet must be fully checked and every stated
    # destination must match the model. Failure raises before anything is
    # sealed, so a rejected opening never occupies the shift.
    review = qualify(model, witnesses)
    confirmed = {row['expected'] for row in review['witnesses'] if row['expected'] == row['actual']}
    if not {'hold', 'release'} <= confirmed:
        raise ValueError('quality control sheet needs a confirmed hold and a confirmed release')
    quality_carts = {token(field(line, 'cart'), 'witness cart') for line in witnesses}
    if quality_carts & set(identities):
        raise ValueError('quality control carts must not repeat in the pending ticket list')
    if review['state'] != 'approved':
        raise ValueError('quality control sheet did not approve the model')

    options = []
    for mode in CARRIERS:
        card_request = {'shift': shift, 'mode': mode, 'model': model}
        try:
            card = Seal.load(card_request)
        except ValueError as exc:
            options.append({'mode': mode, 'feasible': False, 'reason': str(exc),
                            'automatic': [], 'manual': [], 'automatic_count': 0})
            continue
        automatic, manual = _project(card, pending)
        options.append({'mode': mode, 'feasible': True, 'automatic': automatic, 'manual': manual,
                        'automatic_count': len(automatic)})

    feasible = [option for option in options if option['feasible']]
    if not feasible:
        raise ValueError('no carrier can host this model')
    # Programmatic trade-off: keep the largest set of automatic floor actions.
    # On a tie the QR reader wins because it carries the full inspection set,
    # so the safer full-evidence quarantine path stays automatic.
    ranking = sorted(feasible, key=lambda option: (option['automatic_count'], option['mode'] == 'qr'),
                     reverse=True)
    chosen = ranking[0]
    card = Seal.load({'shift': shift, 'mode': chosen['mode'], 'model': model})
    basis = {'rule': 'maximize-automatic-tickets; tie prefers qr full-evidence reader',
             'chosen_mode': chosen['mode'],
             'automatic_count': chosen['automatic_count'], 'pending_count': len(pending),
             'options': [{'mode': option['mode'], 'feasible': option['feasible'],
                          'reason': option.get('reason'), 'automatic_count': option['automatic_count'],
                          'manual_count': len(option['manual'])} for option in options],
             'preserved_actions': chosen['automatic'], 'deferred_to_manual': chosen['manual']}
    return OpeningPlan(shift, card, review, basis)


@dataclass(frozen=True)
class OpeningPlan:
    shift: str
    card: Seal
    review: dict
    basis: dict

    def record(self, fingerprint):
        return {'shift': self.shift, 'mode': self.card.mode, 'card_fingerprint': fingerprint,
                'reader': self.card.mark, 'quality': {'state': self.review['state'],
                                                       'error_weight': self.review['error_weight'],
                                                       'weight': self.review['weight'],
                                                       'witnesses': self.review['witnesses']},
                'selection': self.basis}

    def preview(self):
        card = self.card.wire()
        return {'state': 'planned', 'card': card, 'opening': self.record(card['fingerprint'])}
