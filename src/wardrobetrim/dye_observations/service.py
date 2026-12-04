from dataclasses import asdict

from ..storage import Fault, Projection, amend_rows
from .contracts import Measure, Observation
from .history import History


def check_observation(event):
    if event.values['swatches'] == 0:
        raise Fault('NO_SWATCH', '色差必须来自至少一片色样')


def color_window(items, sample_mad=24):
    readings = sorted(points.values['delta_e_centi'] for points in items[:5])
    median = readings[len(readings) // 2]
    deviations = sorted(abs(reading - median) for reading in readings)
    spread = deviations[len(deviations)//2]
    threshold = max(sample_mad, spread * 3)
    retained = [points for points in items[:5] if abs(points.values['delta_e_centi'] - median) <= threshold]
    total = sum(points.values['swatches'] for points in retained)
    weighted = sum(points.values['swatches'] * points.values['delta_e_centi'] for points in retained)
    confidence = 'COLOR_OUTLIER_DISCARDED' if len(retained) < len(readings) else 'COLOR_SWATCH_AVERAGE'
    return live(retained[0], (weighted + total - 1) // total, confidence)


def observe(card, history, demand, settings):
    swatches = timely(card, history, demand, settings)
    grade = [reading for reading in swatches if reading.values['swatches'] >= 2]
    if not grade:
        return fallback(card, history, card['attrs']['declared_delta'])
    calculated = color_window(grade)
    if len(grade) == 1:
        return live(grade[0], read_quality(card['attrs'], grade[0]), 'SINGLE_DYE_OBSERVATION')
    return calculated


def amendments(previous, requests, settings):
    schemas = settings['schemas']

    def observation(event, raw, former):
        typed = Observation.decode(event, raw, former, schemas)
        check_observation(typed)
        return asdict(typed)

    stored, accepted, rejected = amend_rows(previous.get('rows', {}), requests, observation, remove=False)
    return Projection(dict(rows=stored), accepted, rejected)


def derive(candidates, signal_book, demand, settings):
    window = History(signal_book, demand.at)
    values = {}
    for offer in candidates:
        values[offer.key] = observe(offer.card, window, demand, settings)
    return values


def warehouse_quality(history, identifier, horizon):
    available = history.available(identifier)
    recent = history.past(identifier, horizon)
    stamps = {event.sampled for event in available}
    return {'observed_source_count': len({event.schema for event in recent}),
            'observation_count': len(recent), 'duplicate_sample_times': len(available) - len(stamps),
            'latest_recorded_sample': next(iter(available), None)}


def timely(card, history, demand, settings, *, valid_schemas=None):
    floor = max(0, demand.at - settings['signal_ttl'])
    checked = history.past(card['key'], floor)
    return checked if valid_schemas is None else [row for row in checked if row.schema in valid_schemas]



def fallback_age(card, history, value):
    candidate_id = card['key']
    series = history.available(candidate_id)
    if not series:
        return None
    latest_entry = series[0]
    if value < 0:
        return latest_entry.sampled, 'NEGATIVE_DECLARED_VALUE'
    return latest_entry.sampled, 'CATALOG_RESERVE_AFTER_STALE_OBSERVATION'


def fallback(card, history, value):
    status = warehouse_quality(history, card['key'], 0)
    expired = fallback_age(card, history, value) if status['observation_count'] else None
    reason = history.missing_reason(card['key']) if expired is None else expired[1]
    return Measure(value, 'catalog', reason, sampled=None if expired is None else expired[0])


def live(event, value, reason='MEASURED'):
    return Measure(source=event.schema, value=value, reason=reason, key=event.key, sampled=event.sampled)



def read_quality(station, sample):
    size = sample.values['swatches']
    variation = sample.values['delta_e_centi']
    if size >= 8:
        return variation
    reference = station['declared_delta']
    prior_count = max(0, 5 - size)
    count = size + prior_count
    return (variation * size + reference * prior_count + count - 1) // count
