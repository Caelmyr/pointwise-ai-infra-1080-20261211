"""Station records across scanner, model image and unloading tests."""
from pathlib import Path
from tempfile import TemporaryDirectory

from sortfolio.counter import Counter
from sortfolio.counter.simulate import event
from sortfolio.logbook import TrayLog


def data(*rows, key='mezzanine', generation='sales-floor'):
    return {'shards': [{'key': key, 'rows': list(rows)}], 'station': key,
            'generation': generation, 'features': ['tear', 'seam']}


def model(generation='west-loop'):
    return {'generation': generation, 'features': ['tear', 'seam'], 'class_mass': {'hold': 3, 'release': 3},
            'conditional': {'hold': {'seam': '3/5', 'tear': '4/5'},
                            'release': {'seam': '2/5', 'tear': '1/5'}}}


def card(mode='qr', shift='early', generation='west-loop'):
    return {'shift': shift, 'mode': mode, 'model': model(generation)}


def ticket(cart='three', shift='early', mode='qr', present=()):
    return {'shift': shift, 'cart': cart, 'mode': mode, 'present': list(present),
            'observed': ['seam','tear'] if mode=='qr' else ['seam']}


def witness(cart, outcome, tags=(), weight=1):
    return {'cart': cart, 'observed': ['seam','tear'], 'present': list(tags), 'expected': outcome, 'weight': weight}


def testing_book(case):
    scratch = Path(case.enterContext(TemporaryDirectory()))
    path = scratch/'floor.db'
    return Counter(TrayLog(path)), path
