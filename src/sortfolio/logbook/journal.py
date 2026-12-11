"""SQLite repository for one irreversible shift seal and its cart-decision receipts."""
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3

from ..cards import Seal, digest
from ..labels import token

SCHEMA = '''
CREATE TABLE IF NOT EXISTS cards(shift TEXT PRIMARY KEY, card TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS openings(shift TEXT PRIMARY KEY, record TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS receipts(
    seq INTEGER PRIMARY KEY,
    shift TEXT NOT NULL REFERENCES cards(shift),
    cart TEXT NOT NULL,
    source TEXT NOT NULL,
    result TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    UNIQUE(shift, cart)
);
CREATE INDEX IF NOT EXISTS shift_receipts ON receipts(shift,seq);
'''


def json_text(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


class Conflict(ValueError):
    """An identity has already been committed to a different request."""


class Unknown(ValueError):
    """No sealed object has the specified identity."""


class TrayLog:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def session(self, write=False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=2)
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.executescript(SCHEMA)
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            with db:
                yield db
        finally:
            db.close()

    def seal(self, card):
        prepared = card.wire()
        value = json_text(prepared)
        with self.session(write=True) as connection:
            previous = connection.execute('SELECT card FROM cards WHERE shift=?', (card.shift,)).fetchone()
            if previous and previous[0] != value:
                raise Conflict('shift already sealed')
            if previous is None:
                connection.execute('INSERT INTO cards(shift,card) VALUES (?,?)', (card.shift, value))
        return prepared

    def open_shift(self, plan):
        """Seal the chosen card and its selection basis in one transaction."""
        prepared = plan.card.wire()
        card_value = json_text(prepared)
        opening = plan.record(prepared['fingerprint'])
        opening_value = json_text(opening)
        with self.session(write=True) as connection:
            previous = connection.execute('SELECT card FROM cards WHERE shift=?', (plan.shift,)).fetchone()
            if previous and previous[0] != card_value:
                raise Conflict('shift already sealed')
            if previous is None:
                connection.execute('INSERT INTO cards(shift,card) VALUES (?,?)', (plan.shift, card_value))
            connection.execute('INSERT OR IGNORE INTO openings(shift,record) VALUES(?,?)',
                               (plan.shift, opening_value))
            stored = connection.execute('SELECT record FROM openings WHERE shift=?', (plan.shift,)).fetchone()
            if stored[0] != opening_value:
                raise Conflict('shift opening basis conflicts with the sealed card')
        return {'state': 'sealed', 'card': prepared, 'opening': opening}

    def read_opening(self, shift):
        token(shift, 'shift')
        with self.session() as connection:
            stored = connection.execute('SELECT record FROM openings WHERE shift=?', (shift,)).fetchone()
        if stored is None:
            raise Unknown('no programmatic opening for shift')
        return json.loads(stored[0])

    @staticmethod
    def find(connection, shift):
        token(shift, 'shift')
        stored = connection.execute('SELECT card FROM cards WHERE shift=?', (shift,)).fetchone()
        if stored is None:
            raise Unknown('no sealed card for shift')
        return Seal.recover(shift, json.loads(stored[0]))

    def card(self, shift):
        with self.session() as connection:
            return self.find(connection, shift)

    @staticmethod
    def load_receipt(connection, shift, cart):
        sql = 'SELECT source,result,fingerprint FROM receipts WHERE shift=? AND cart=?'
        found = connection.execute(sql, (shift, cart)).fetchone()
        if found is None:
            return None
        source, result, fingerprint = found
        result = json.loads(result)
        if digest({'source': json.loads(source), 'result': result}) != fingerprint:
            raise ValueError('receipt does not match its fingerprint')
        return source, result

    def route(self, ticket, sorter):
        wire = ticket.wire()
        source = json_text(wire)
        with self.session(write=True) as connection:
            card = self.find(connection, ticket.shift)
            prior = self.load_receipt(connection, ticket.shift, ticket.cart)
            if prior:
                if prior[0] != source:
                    raise Conflict('cart identity conflicts with receipt')
                return prior[1]
            result = sorter(card, ticket)
            stamp = digest({'source': wire, 'result': result})
            connection.execute('INSERT INTO receipts(shift,cart,source,result,fingerprint) VALUES(?,?,?,?,?)',
                               (ticket.shift, ticket.cart, source, json_text(result), stamp))
            return result

    def read(self, shift, cart):
        token(shift, 'shift')
        token(cart, 'cart')
        with self.session() as connection:
            record = self.load_receipt(connection, shift, cart)
            if record is None:
                raise Unknown('no cart receipt')
            return record[1]
