"""Assemble a one-carrier shift card and verify what survives a restart."""
from dataclasses import dataclass

from ..labels import field, token
from .binary import Model, digest

CARRIERS = ('paper', 'qr')


def carrier(mode):
    if mode not in CARRIERS:
        raise ValueError('unknown ticket carrier')
    return mode


@dataclass(frozen=True)
class Seal:
    shift: str
    mode: str
    model: Model
    mark: str

    @classmethod
    def load(cls, request):
        shift = token(field(request, 'shift'), 'shift')
        mode = carrier(field(request, 'mode'))
        model = Model.load(field(request, 'model'))
        mark = token(request.get('mark', 'counter'), 'reader mark')
        if mode == 'paper' and 'seam' not in model.features:
            raise ValueError('paper reader needs its seam indicator')
        return cls(shift, mode, model, mark)

    def body(self):
        return {'shift': self.shift, 'mode': self.mode, 'model': self.model.wire(), 'mark': self.mark}

    def wire(self):
        body = self.body()
        return dict(body, fingerprint=digest(body))

    @classmethod
    def recover(cls, expected, data):
        card = cls.load(data)
        if card.shift != expected or card.wire() != data:
            raise ValueError('card does not match its seal')
        return card

    @property
    def observes(self):
        return self.model.features if self.mode == 'qr' else ('seam',)

    def print_spec(self):
        return {'header': 'FULL' if self.mode == 'qr' else 'SEAM', 'reader': self.mark,
                'shift': self.shift, 'positions': list(self.observes), 'fingerprint': self.wire()['fingerprint']}
