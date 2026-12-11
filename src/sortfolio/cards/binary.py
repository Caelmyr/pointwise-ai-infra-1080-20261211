"""Canonical wire formats for model cards engraved on offline readers."""
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import re

from ..labels import CLASSES, bounded, field, indicator_set, token

RATIONAL = re.compile(r'[+-]?\d{1,4096}(/[0-9]{1,4096})?\Z', re.ASCII)


def fraction(text, label):
    if not isinstance(text, str) or not RATIONAL.fullmatch(text):
        raise ValueError(f'invalid {label}')
    try:
        return Fraction(text)
    except ZeroDivisionError as exc:
        raise ValueError(f'invalid {label}') from exc


def digest(record):
    payload = json.dumps(record, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    return sha256(payload.encode('ascii')).hexdigest()


@dataclass(frozen=True)
class Model:
    features: tuple[str, ...]
    generation: str
    mass: dict
    conditional: dict

    @classmethod
    def load(cls, row):
        features = tuple(sorted(indicator_set(field(row, 'features'))))
        if not features:
            raise ValueError('model has no inspection features')
        generation = token(field(row, 'generation'), 'generation')
        supplied = field(row, 'class_mass')
        conditionals = field(row, 'conditional')
        masses, rates = {}, {}
        for label in CLASSES:
            masses[label] = bounded(field(supplied, label), 0, 16384*10**9, 'class mass')
            wires = field(conditionals, label)
            if not isinstance(wires, dict) or set(wires) != set(features):
                raise ValueError('incomplete model rates')
            values = {key: fraction(wires[key], 'conditional probability') for key in features}
            if any(not (0 < value < 1) for value in values.values()):
                raise ValueError('conditionals must be between zero and one')
            rates[label] = values
        return cls(features, generation, masses, rates)

    def wire(self):
        return {'features': list(self.features), 'generation': self.generation, 'class_mass': self.mass.copy(),
                'conditional': {label: {key: str(value) for key, value in fields.items()}
                                for label, fields in self.conditional.items()}}
