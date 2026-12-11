"""Explain relative evidence from signs and checked negative indicators."""
from dataclasses import dataclass
from fractions import Fraction

from ..cards import Model
from ..labels import field, indicator_set


@dataclass(frozen=True)
class Signs:
    present: frozenset[str]
    observed: frozenset[str]

    @classmethod
    def load(cls, mark, features):
        present = indicator_set(field(mark, 'present'))
        observed = indicator_set(field(mark, 'observed'))
        if not present <= observed <= set(features):
            raise ValueError('invalid checked indicators')
        return cls(present, observed)

    def wire(self):
        return {'present': sorted(self.present), 'observed': sorted(self.observed)}


def evaluate(hold, passed, hit):
    return hold / passed if hit else (1 - hold) / (1 - passed)


def evidence(model, feature, hit):
    return evaluate(model.conditional['hold'][feature], model.conditional['release'][feature], hit)


def classify(odds):
    if odds >= 2:
        return 'hold'
    return 'release' if odds <= Fraction(2, 3) else 'review'


def infer(model, mark, include_unchecked=True):
    model = model if isinstance(model, Model) else Model.load(model)
    signs = Signs.load(mark, model.features)
    checked = model.features if include_unchecked else sorted(signs.observed)
    odds = Fraction(model.mass['hold'] + 1, model.mass['release'] + 1)
    contributions = []
    for tag in checked:
        hit = tag in signs.present
        ratio = evidence(model, tag, hit)
        odds *= ratio
        contributions.append({'tag': tag, 'present': hit, 'factor': str(ratio)})
    return {'odds': str(odds), 'action': classify(odds), 'factors': contributions}


def odds_limits(body):
    data = Model.load(field(body, 'model'))
    signs = Signs.load(body, data.features)
    choices = [tag for tag in data.features if tag not in signs.observed]
    known = Fraction(infer(data, body, include_unchecked=False)['odds'])
    lower = upper = known
    minima, maxima = [], []
    for tag in choices:
        pos, neg = (evidence(data, tag, side) for side in (True, False))
        lower *= min(pos, neg)
        upper *= max(pos, neg)
        if pos < neg:
            minima.append(tag)
        elif pos > neg:
            maxima.append(tag)
    return {'observed_odds': str(known), 'min_if_completed': str(lower), 'max_if_completed': str(upper),
            'min_present': minima, 'max_present': maxima, 'extra_checks': len(choices),
            'bound_routes': [classify(lower), classify(upper)]}
