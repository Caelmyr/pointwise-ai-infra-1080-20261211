"""Verify event identity and list station receipts."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

from .marks import Event, array, field, token


def remember(events, row):
    prior = events.setdefault(row.event, row)
    if prior != row:
        raise ValueError(f'conflicting event {row.event}')


@dataclass(frozen=True)
class Station:
    key: str
    rows: tuple[Event, ...]
    copies: int

    @classmethod
    def load(cls, document):
        name = token(field(document, 'key'), 'station file')
        rows = array(field(document, 'rows'), 512, 'inspection rows')
        events = {}
        for body in rows:
            remember(events, Event.unpack(body))
        return cls(name, tuple(sorted(events.values(), key=lambda row: row.event)), len(rows) - len(events))


@dataclass(frozen=True)
class Batch:
    stations: tuple[Station, ...]
    events: tuple[Event, ...]
    retried: int

    @classmethod
    def load(cls, documents):
        stations, events = {}, {}
        retry_count = row_count = 0
        for source in array(documents, 128, 'station files'):
            station = Station.load(source)
            row_count += len(source['rows'])
            if row_count > 16384:
                raise ValueError('batch row budget exceeded')
            previous = stations.setdefault(station.key, station)
            if previous is not station:
                if previous.rows != station.rows:
                    raise ValueError(f'conflicting station file {station.key}')
                retry_count += 1
            for record in station.rows:
                remember(events, record)
        return cls(tuple(stations[key] for key in sorted(stations)),
                   tuple(events[key] for key in sorted(events)), retry_count)

    @property
    def fingerprint(self):
        payload = json.dumps([row.wire() for row in self.events], sort_keys=True, separators=(',', ':'))
        return sha256(payload.encode('ascii')).hexdigest()

    def summary(self):
        receipts = []
        for station in self.stations:
            counts = Counter(event.state for event in station.rows)
            receipts.append({'key': station.key, 'seen': len(station.rows), 'duplicates': station.copies,
                             'states': dict(counts)})
        return {'stations': receipts, 'events': len(self.events), 'replayed_files': self.retried,
                'cross_station_retries': sum(item['seen'] for item in receipts) - len(self.events),
                'fingerprint': self.fingerprint}

    def trace(self, event):
        key = token(event, 'event id')
        observed = next((row for row in self.events if row.event == key), None)
        if observed is None:
            raise ValueError('unknown inspection event')
        matches = [station.key for station in self.stations if observed in station.rows]
        return {'event': observed.wire(), 'station_files': matches}

    def inventory(self):
        generations = defaultdict(Counter)
        for event in self.events:
            generations[event.generation][event.state] += 1
        return {key: dict(count) for key, count in sorted(generations.items())}
