"""Validated sparse binary evidence for physical inspection events."""
from dataclasses import dataclass
import re

CLASSES = ('hold', 'release')
CODE = re.compile(r'[a-zA-Z0-9_.-]{1,72}\Z')


def field(value, key):
    if not isinstance(value, dict) or key not in value:
        raise ValueError(f'missing {key}')
    return value[key]


def token(text, kind):
    if not isinstance(text, str) or not CODE.fullmatch(text):
        raise ValueError(f'invalid {kind}')
    return text


def bounded(value, low, high, description):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'invalid {description}')
    return value


def array(items, cap, description):
    if not isinstance(items, list) or len(items) > cap:
        raise ValueError(f'invalid {description}')
    return items


def indicator_set(value, maximum=32):
    return frozenset(token(tag, 'inspection code') for tag in array(value, maximum, 'inspection codes'))


@dataclass(frozen=True, order=True)
class Event:
    event: str
    generation: str
    label: str
    weight: int
    tags: frozenset[str]
    state: str

    @classmethod
    def unpack(cls, data):
        state = field(data, 'state')
        if state not in ('train', 'witness', 'pad'):
            raise ValueError('invalid inspection state')
        label = field(data, 'label')
        if label not in CLASSES and not (state == 'pad' and label is None):
            raise ValueError('invalid outcome label')
        return cls(token(field(data, 'event'), 'event id'), token(field(data, 'generation'), 'generation'),
                   label, bounded(field(data, 'weight'), 0 if state == 'pad' else 1, 10**9, 'event weight'),
                   indicator_set(field(data, 'tags')), state)

    def wire(self):
        return {'event': self.event, 'generation': self.generation, 'label': self.label,
                'weight': self.weight, 'tags': sorted(self.tags), 'state': self.state}
