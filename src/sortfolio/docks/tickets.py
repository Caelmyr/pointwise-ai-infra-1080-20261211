"""Handle new and old ticket carriers according to the sealed reader cassette."""
from dataclasses import dataclass

from ..cards import carrier
from ..labels import field, indicator_set, token
from ..signals import infer

BELTS = {'release': 'restock-belt', 'hold': 'quarantine-lane', 'review': 'review-cart'}


@dataclass(frozen=True)
class Ticket:
    shift: str
    cart: str
    mode: str
    present: frozenset[str]
    observed: frozenset[str]

    @classmethod
    def load(cls, wire):
        shift = token(field(wire, 'shift'), 'shift')
        cart = token(field(wire, 'cart'), 'cart')
        mode = carrier(field(wire, 'mode'))
        present = indicator_set(field(wire, 'present'))
        observed = indicator_set(field(wire, 'observed'))
        if not present <= observed:
            raise ValueError('positive indicator has no observation')
        if mode == 'paper' and observed != {'seam'}:
            raise ValueError('paper ticket needs exactly the seam check')
        return cls(shift, cart, mode, present, observed)

    def wire(self):
        return {'shift': self.shift, 'cart': self.cart, 'mode': self.mode,
                'present': sorted(self.present), 'observed': sorted(self.observed)}


def sort_cart(card, ticket):
    if ticket.shift != card.shift:
        raise ValueError('ticket belongs to another shift')
    if ticket.mode != card.mode:
        outcome = {'action': 'review', 'reason': 'carrier-unavailable'}
    else:
        if set(card.observes) != ticket.observed:
            raise ValueError('ticket inspections do not match the reader plan')
        # Only actually inspected positions may move the odds. An absent
        # position means "not checked" and contributes no factor, so a reader
        # can never invent a negative reading for an indicator nobody looked at.
        outcome = infer(card.model, ticket.wire(), include_unchecked=False)
    outcome['mode'] = ticket.mode
    outcome['reader_mode'] = card.mode
    return dict(outcome, cart=ticket.cart, shift=ticket.shift, belt=BELTS[outcome['action']],
                card_fingerprint=card.wire()['fingerprint'])


def preview_tray(card, sources):
    from ..labels import array

    outputs = {}
    for source in array(sources, 128, 'preview carts'):
        ticket = Ticket.load(source)
        if outputs.setdefault(ticket.cart, ticket) != ticket:
            raise ValueError(f'duplicate cart {ticket.cart} conflicts')
    return [sort_cart(card, ticket) for ticket in outputs.values()]
