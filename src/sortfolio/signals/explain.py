"""Compare complete witness errors with the reference image used by a scanner."""
from fractions import Fraction

from ..cards import Model, fraction
from ..labels import array, field, token
from .score import Signs, classify, evidence, infer


def observed_disagreement(body):
    model = Model.load(field(body, 'model'))
    rows = []
    for record in array(field(body, 'scans'), 128, 'scanner reports'):
        cart = token(field(record, 'cart'), 'cart')
        signs = Signs.load(record, model.features)
        if signs.observed != set(model.features):
            raise ValueError('physical comparison requires full observation')
        scanned = fraction(field(record, 'odds_readback'), 'reader odds')
        if scanned <= 0:
            raise ValueError('invalid readback odds')
        wanted = infer(model, signs.wire())
        reference = Fraction(wanted['odds'])
        rows.append({'cart': cart, 'computed_odds': str(reference), 'readback': str(scanned),
                     'difference': str(scanned - reference), 'reference_route': wanted['action'],
                     'reader_route': classify(scanned), 'match': scanned == reference})
    return {'results': rows, 'misread': [row['cart'] for row in rows if not row['match']]}


def change_one(body):
    """Show which single observed mark on a complete card can move a cart."""
    model = Model.load(field(body, 'model'))
    signs = Signs.load(body, model.features)
    if signs.observed != set(model.features):
        raise ValueError('not a complete scanner card')
    start = infer(model, signs.wire())
    start_odds = Fraction(start['odds'])
    walks = []
    for tag in model.features:
        present = tag in signs.present
        without = start_odds / evidence(model, tag, present)
        changed = without * evidence(model, tag, not present)
        walks.append({'bit': tag, 'flip_to_present': not present, 'odds': str(changed),
                      'route': classify(changed), 'moves': classify(changed) != start['action']})
    return {'before': start, 'bits': walks}
