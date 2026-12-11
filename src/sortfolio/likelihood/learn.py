"""Current station-local fit used for individual scanner calibration."""
from dataclasses import dataclass
from fractions import Fraction

from ..labels import Batch, CLASSES, field, indicator_set, token


@dataclass(frozen=True)
class Tally:
    generation: str
    features: tuple[str, ...]
    class_mass: dict
    positives: dict
    train: int

    @classmethod
    def on(cls, rows, feature_codes, generation):
        mass = dict.fromkeys(CLASSES, 0)
        positives = {label: dict.fromkeys(feature_codes, 0) for label in CLASSES}
        kept = 0
        for row in rows:
            if row.state != 'train' or row.generation != generation:
                continue
            mass[row.label] += row.weight
            for feature in row.tags.intersection(feature_codes):
                positives[row.label][feature] += row.weight
            kept += 1
        return cls(generation, tuple(sorted(feature_codes)), mass, positives, kept)

    def rate(self, label, feature):
        return Fraction(self.positives[label][feature] + 1, self.class_mass[label] + 2)

    def summary(self):
        estimates = {label: {tag: str(self.rate(label, tag)) for tag in self.features} for label in CLASSES}
        return {'observations': self.train, 'generation': self.generation, 'weights': self.class_mass,
                'present': self.positives, 'smoothed': estimates}


def register_input(body):
    chosen = indicator_set(field(body, 'features'))
    if not chosen:
        raise ValueError('select at least one inspection code')
    generation = token(field(body, 'generation'), 'generation')
    return Batch.load(field(body, 'shards')), chosen, generation


def station_statistics(body):
    batch, features, generation = register_input(body)
    reports = []
    for station in batch.stations:
        sampling = Tally.on(station.rows, features, generation)
        reports.append(dict(sampling.summary(), station=station.key))
    return {'stations': reports, 'shipment': batch.fingerprint}


def learn(body):
    # Pool the canonical, de-duplicated event identities. Re-cutting the same
    # batch into different shards (or re-sending legal duplicates) must not
    # change any fitted value, so smoothing is applied once on the whole
    # shipment rather than averaged from per-shard estimates.
    batch, features, generation = register_input(body)
    tally = Tally.on(batch.events, features, generation)
    return {'features': list(tally.features), 'generation': generation,
            'class_mass': tally.class_mass,
            'conditional': {label: {tag: str(tally.rate(label, tag)) for tag in tally.features}
                            for label in CLASSES}}
